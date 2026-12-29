# Routing, budgets and deadlines

## Policy configuration

Policies live in `config/routes.yaml`; model adapters live under `providers`.
The reference R0/R1 pair is:

```yaml
policies:
  R0:
    version: 1
    id: R0
    tasks: [invoice_due_v1, payment_days_v1]
    primary: local_p
    fallback: local_f
    max_attempts: 2
    deadline_ms: 30000
    attempt_timeout_ms: [12000, 16000]
    finalize_reserve_ms: 500
    fallback_min_ms: 2000
    fallback_on: [TIMEOUT, HTTP_429, HTTP_5XX, CIRCUIT_OPEN, INVALID_JSON,
                  SCHEMA_INVALID, BAD_CITATION, DUE_MISMATCH]
    escalate_on_multiple_durations: false
    egress: local_only
    shadow_basis_points: 0
    external_budget_microusd: 0
    request_budget_microusd: 2000
    daily_budget_microusd: 2000000

  R1:
    # same, except:
    escalate_on_multiple_durations: true
```

R1 changes exactly one behaviour: a runtime-valid primary answer may be replaced
when the payment contract contains multiple distinct durations. R0 and R1 have
separate policy digests; `fv replay` reports the diff and both snapshots.

### Strict configuration

Loading uses a duplicate-key-rejecting YAML loader, environment expansion and
Pydantic models with `extra="forbid"`. Startup fails for:

- unknown keys, duplicate YAML keys, invalid names or duplicate mappings
- unknown provider/task references, or primary == fallback
- unsupported task/provider pairs
- missing prompts, aliases that resolve to nothing, or alias cycles
- missing bounds/prices for paid remote providers
- remote providers outside the egress allowlist, or without an external budget
- remote policies without an exact-match synthetic catalogue
- an unknown active policy

Aliases are one-hop or chained maps to canonical tasks; canonical task names
always resolve to themselves and cannot be remapped. The loader resolves and
validates every alias at startup, rejecting cycles. HTTPX SDK retries are
disabled (`retries=0`); the policy budget is the only retry allowance.

A reload uses the same validation, swaps the snapshot atomically, and retains
the previous valid snapshot on error while logging a configuration error.
`fv serve` installs a `SIGHUP` handler; provider/model changes should use a full
restart. Requests pin the snapshot they admitted under.

## Order of decisions

The orchestrator implements this state machine:

1. **Admit** — authenticate, resolve task, deduplicate, precheck input. Reserve
   capacity before dispatch. Stop on non-recoverable input.
2. **Check P** — stop on safety refusal, loss of authorisation or validator
   outage. Serve an accepted P unless the candidate's soft trigger applies.
3. **Consider F** — only configured recoverable failures or the enabled soft
   trigger permit F. Recheck permission, cost and time. Never forward P's output.
4. **Check F** — use the original source and the same checks. Serve valid F.
   Honour explicit abstention/refusal. Never start a third attempt.
5. **Finish** — commit one terminal state plus outbox event. Late results,
   shadow jobs or duplicate events cannot replace it.

### Fallback on primary outcomes

| P outcome | F considered? | If F fails / unavailable |
| --- | --- | --- |
| `PASS`, soft trigger off | No | — |
| `PASS`, soft trigger on | Yes, if allowed by time/budget | Keep valid P if still within deadline |
| `INVALID_JSON`, `SCHEMA_INVALID`, `BAD_CITATION`, `DUE_MISMATCH` | Yes if listed in `fallback_on` | No answer if both fail |
| `TIMEOUT`, `HTTP_429`, `HTTP_5XX`, `CIRCUIT_OPEN` | Yes if listed | No answer if P is invalid |
| `ABSTAIN` | No | — (422 `ABSTAIN`) |
| `SAFETY_STOP` | No | — (422 `SAFETY_STOP`) |
| `VALIDATOR_ERROR` | No | — (503, never fallback) |

When F is optional (soft trigger), a still-valid P is retained if F is
unavailable, over budget, timed out, rejected by an ordinary check, or has a
circuit open. P is **not** restored after an F explicit abstention, F safety
stop or validator outage. A hard rejection of P always rules out reuse.

### Attempt limit

`max_attempts` is 1 or 2. The gateway can never make a third call. With
`max_attempts: 1`, a rejected P yields `CHECK_FAILED` or an infrastructure
failure; a valid P is served directly. The Studio's "1 attempt" scenario shows
the route changes: 1/4 useful, C014 restored but I017 and C021 lost.

## Deadlines

The gateway uses a monotonic clock from request start through response commit.
For each lane:

```text
remaining_ms = deadline_ms - elapsed_ms - finalize_reserve_ms
call_timeout = min(configured_attempt_timeout, remaining_ms)
```

- F starts only if `remaining_ms >= fallback_min_ms`.
- A call times out at `call_timeout`; late completions are ignored/cancelled.
- No success is returned after the deadline. A success that crosses the deadline
  is converted to `504 DEADLINE_EXCEEDED`.
- The reserve is for finalisation (commit/response); it is not available to
  start a call.

### Boundary example

Test profile: deadline 3,000 ms, reserve 200 ms, fallback minimum 900 ms.

- At 1,900 ms elapsed: remaining = 3,000 − 1,900 − 200 = **900 ms** → F is
  eligible.
- At 1,901 ms elapsed: remaining = **899 ms** → F is skipped.
- A rejected P with insufficient time returns 422 `ABSTAIN` with reason
  `INSUFFICIENT_TIME` if the response can still be finalised.
- A spent deadline returns 504 `DEADLINE_EXCEEDED`.

The offline replay uses recorded service/validation times and a fixed gateway
overhead. Changing a deadline can truncate an observed attempt; a longer
deadline cannot reveal a response that was never captured.

## Capacity and circuit breaker

- One active generation per local model (`max_concurrency: 1`) and a bounded
  gateway queue (default 8). Excess work is rejected with 429; queue time counts
  toward elapsed time.
- Five consecutive transport failures (timeout / 5xx / transport unavailable)
  for one provider open a 30 s circuit. One half-open probe is allowed after
  cooldown. Semantic check failures and 429 responses do not open the circuit.
- A 429 is a provider rate limit, not a transport circuit failure.
- Capacity is acquired before budget is reserved; both are released/retained
  correctly if the lane does not proceed.

## Budgets and reservations

All costs are integer microdollars. See the repository
[cost model](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/cost-model.md).

Before dispatch, the upper bound is reserved atomically against:

- the request budget (sum of reservations/settlements on the trace)
- the UTC-day budget (sum across all traces)
- the external budget for remote providers (per request)

The reservation and attempt intent commit together before external I/O. On
completion, actual usage is settled when available; otherwise the reservation is
retained and the cost remains unresolved. Unused reservation is released.
Timeout is not free. Missing bounds/prices disable paid dispatch through config
validation.

The daily budget returns `Retry-After` until the next UTC midnight; other budget
limits return a short retry hint. A queue rejection returns 429 with
`Retry-After: 1`.

## Idempotency and recovery

- Idempotency is bound to caller + key for 24 hours, including operation, body
  digest, policy ID and policy digest.
- Request/intent inserts and budget reservations use `BEGIN IMMEDIATE`.
- A duplicate same-body request returns the saved terminal response (including
  errors after admission) and never calls a provider.
- A different body returns `409 KEY_CONFLICT`; an unfinished duplicate returns
  `409 IN_PROGRESS`.
- Startup recovery marks incomplete requests/attempts `UNKNOWN`, retains
  reservations, and emits `request.unknown`. It never reissues a call.
- Terminal state and outbox event commit together. If commit fails after a
  provider call, the gateway returns 503 and withholds success.

The design cannot guarantee exactly one provider charge across a network
failure; reconciliation is an operator responsibility.

## Outbox worker

`fv worker` drains a bounded batch of pending events, acknowledges each only
after the subscriber accepts it, and leaves failed events pending for the next
run. `--export PATH` appends redacted event metadata as JSONL. The worker never
repeats model calls and never touches foreground request state.

## Shadow evaluation (preview status)

The sampling rule from specification section 07 is implemented and tested:
`SHA-256(trace_id + "/" + experiment_id)`, first eight bytes big-endian modulo
10,000, selected when below `shadow_basis_points`. Default basis points are 0.
The local foreground path does not enqueue shadow jobs in this preview; the
background shadow pipeline is **NOT RUN** and described as a limitation. Any
future shadow/judge work must use a separate finite allowance and concurrency
slot, never borrow foreground capacity, and never repeat an uncertain paid call.

## Related pages

- [Gateway API](Gateway-API)
- [Evidence bundle and CLI](Evidence-Bundle-and-CLI)
- [Operations and rollback](Operations-and-Rollback)
- [ADR 0003](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0003-sqlite-outbox-and-unknown-attempts.md)

## Preview.2 deadline finalisation

Persistence is part of the deadline. The terminal commit records the intended
success, then rechecks monotonic elapsed time; if the deadline passed, the state
and outbox are corrected to a 504 terminal result without choices. Idempotent
replay returns the 504 and does not re-dispatch. The trace and outbox remain
consistent with the final response. This closes the late-commit window where a
slow commit could previously return 200.

The outbox event is durable independent of request deletion. The worker makes at
most five attempts; after that the event is quarantined and `fv outbox --requeue`
preserves its event id. No model call is repeated on requeue or replay.
