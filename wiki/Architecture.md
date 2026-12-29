# Architecture

## Product boundary

FallbackVerdict answers a narrow release question: **should a candidate routing
policy replace the baseline on the same requests?** It evaluates two extraction
tasks on synthetic documents:

- `invoice_due_v1`: return the explicit amount due in integer cents, currency EUR
  and the cited line ID.
- `payment_days_v1`: return the payment window in days (1–365) and the cited
  line ID.

It does not execute payments, interpret legal obligations for users, browse,
accept attachments, run tools, or stream tokens. The public Studio is offline
and read-only. Only an explicit remote profile can send synthetic catalogue
inputs to an opt-in provider.

## Components

| Component | Location | Responsibility |
| --- | --- | --- |
| Contracts and runtime checks | `backend/fallback_verdict/contracts.py` | Task grammar, strict source parsing, prechecks, strict output parsing, serviceability checks |
| Policy engine | `backend/fallback_verdict/policy.py`, `routing.py` | Strict config validation, alias resolution, immutable snapshots, decision order and deadline helpers |
| Model adapters | `backend/fallback_verdict/adapters.py` | Deterministic fixture, Ollama, OpenAI-compatible and Gemini adapters; normalised usage, refusal, errors and cancellation |
| Local store | `backend/fallback_verdict/store.py` | SQLite WAL, idempotency, attempts, atomic reservations, traces, outbox, recovery |
| Resilience | `backend/fallback_verdict/resilience.py` | Bounded queue, per-model concurrency, transport circuit breaker |
| Orchestrator | `backend/fallback_verdict/orchestrator.py` | Auth checks, request lifecycle, P/F decisions, budgets, observation and typed results |
| API | `backend/fallback_verdict/api.py` | FastAPI routes, request guard, auth dependency, health and trace reads |
| Outbox worker | `backend/fallback_verdict/worker.py` | Bounded drain, subscriber acknowledgement, pending-event recovery |
| Independent scorer and replay | `eval/fallback_verdict_eval/scorer.py`, `replay.py` | Label-only exact scoring, offline clock, report, verdict and gates |
| Imported evidence | `eval/fallback_verdict_eval/evidence.py` | Strict JSON, payload checksums, bundle validation and expected-report verification |
| Studio data | `eval/fallback_verdict_eval/studio.py` | Deterministic static export from CLI report artifacts |
| CLI | `eval/fallback_verdict_eval/cli.py` | `replay`, `explain`, `export-test`, `verify`, `serve`, `worker`, `openapi`, `studio-data` |
| Review UI | `frontend/` | React + TypeScript + Vite review studio; no runtime API dependency |
| CI and security | `.github/workflows/` | Read-only validation, offline comparison, freshness, Frontend, CodeQL and Pages |

## Request lifecycle

A new `POST /v1/chat/completions` request follows this order:

1. **Guard** — the chat request guard enforces a JSON content type, rejects
   compressed bodies, buffers at most 16 KiB, rejects duplicate keys and
   non-finite constants. The FastAPI body is one strict `ChatCompletionRequest`.
2. **Authenticate** — the bearer dependency runs before parameter validation.
   The token is compared in constant time; the raw token is never retained or
   stored. Roles: `owner` may infer and read own traces; `operator` may read all
   traces but cannot infer. Owners may be restricted to a task subset.
3. **Authorise** — the model alias resolves to a task; the caller must be allowed
   to use that task. A remote-egress policy additionally requires an exact
   server-side match in the synthetic catalogue. A client header cannot claim
   synthetic status.
4. **Admit** — the gateway derives a request digest, checks the idempotency key
   for the caller (24 h), and atomically inserts the request and key binding
   before any provider call. Same key + same body returns the saved response;
   same key + different body is `409 KEY_CONFLICT`; an unfinished duplicate is
   `409 IN_PROGRESS`.
5. **Precheck** — the source grammar is parsed and non-recoverable input
   conditions are checked before dispatch. Contradictory invoice arithmetic, a
   missing due line, unsupported currency, no duration or an out-of-range
   duration abstains with 422 and no provider call.
6. **Primary P** — capacity is acquired, budget is reserved atomically with the
   attempt intent, and the provider call is bounded by the smaller of its
   configured timeout and remaining time. Output is validated by the runtime
   checker. No label or severity is visible here.
7. **Consider F** — F starts only for configured recoverable failures or the
   enabled soft trigger. Permission, time and budget are rechecked. P's output
   is never forwarded to F. At most two attempts occur.
8. **Check F** — F uses the original source and the same checks. A valid F is
   served. An explicit abstention or safety stop ends the request with no
   answer; P is not restored. An ordinary F failure keeps a still-valid P when
   the deadline permits. A validator outage always ends in 503.
9. **Commit** — terminal request state and the outbox event commit in one
   SQLite transaction. Only then is a single OpenAI-style choice returned. If
   storage fails after dispatch, the response is withheld and a recovery alert
   is left by the pending intent.
10. **Observe** — `GET /v1/traces/{id}` returns a redacted timeline to the owner
    or an operator. Nothing in a read path triggers inference. A separate worker
    drains the outbox and can export redacted event metadata.

## Storage model

SQLite WAL on one host, with a single writer lock and `BEGIN IMMEDIATE` for
mutations. The DB file is created mode 0600 under the data directory.

| Table | Contents |
| --- | --- |
| `requests` | Trace, caller hash, task, pinned policy ID/digest, request digest, state, terminal/reason code, status, served-by, response cache, elapsed/deadline, timestamps |
| `idempotency` | Caller+key binding to a trace, request digest, policy binding, 24 h expiry |
| `attempts` | Lane, provider, model/revision, prompt digest, state, timings, checks, outcome, usage, cost, price revision |
| `reservations` | Per-attempt upper-bound reservation, actual cost, settlement state, external flag, UTC day |
| `outbox` | Durable event metadata per trace with sequence and delivery timestamp |

Terminal responses (including typed errors after admission) are cached for
idempotent replay. Raw source text is not stored. Raw model output is not stored
in traces or events; the cached response contains only the validated answer or
typed error. Traces and outbox payloads exclude user identifiers and API keys.

## Replay architecture

`eval/fallback_verdict_eval/replay.py` is an offline policy interpreter over the
same runtime check functions used by the gateway. It reads only the bundle's
captured cells and source, never the captures' labels. Labels are loaded
separately by the independent scorer.

The offline clock adds recorded service and validation times for attempted calls
plus one fixed gateway overhead. It skips unattempted costs and can truncate an
observed call when a deadline override makes the call timeout shorter than the
recorded service time. It never invents an answer that was not captured.

## Deployment profiles

| Profile | Status | Notes |
| --- | --- | --- |
| Fixture replay | Implemented and verified | Offline, deterministic |
| Local gateway with fixtures | Implemented and tested | No provider call |
| Local Ollama pair | Development smoke pilot **RUN / BLOCK**; acceptance pair **NOT RUN** | Opt-in `routes.ollama.yaml`; complete capture matrix + live subset; no weights in repo |
| Remote OpenRouter/Gemini | Optional adapters; **NOT RUN** in a real study | Requires remote allowlist, key env, external budget and exact synthetic catalogue match |
| Cloud Pub/Sub/BigQuery/Firestore | **NOT RUN / not included** | No cloud claim is made |
| Shadow worker | Sampling rule implemented; pipeline **NOT RUN** | Foreground path unaffected |

## Why SQLite and an outbox?

The local decision path must work on a laptop and a single host without a paid
database. WAL plus `BEGIN IMMEDIATE` gives atomic budget and idempotency
decisions and a durable outbox in one dependency-free file. The trade-off is
single-host only; see [Operations and rollback](Operations-and-Rollback) for
backups and limits.

## Related decisions

- [ADR 0001](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0001-independent-scorer-boundary.md) — separate runtime checks from independent scoring
- [ADR 0002](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0002-frozen-paired-captures.md) — frozen paired captures and offline replay
- [ADR 0003](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0003-sqlite-outbox-and-unknown-attempts.md) — WAL, reservations and UNKNOWN attempts
- [ADR 0004](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0004-fail-closed-strict-validation.md) — strict parsing and fail-closed behavior

## Preview.2 additions

- `eval/fallback_verdict_eval/corpus.py` generates the deterministic development
  (48 + 24 safety) and acceptance (120 + 24 safety) splits with disjoint families.
- `eval/fallback_verdict_eval/study.py` validates study provenance and applies
  measured live gates; `study_bundle.py` builds checksummed measured bundles.
- `eval/fallback_verdict_eval/promotion.py` evaluates a candidate from the
  protected base with base labels/thresholds/evidence; only candidate `config/`
  is data.
- `scripts/run_cpu_study.py` runs direct captures and two live gateways and
  records process CPU; `scripts/trusted_compare.py` and `check_sensitive.py` are
  the trusted CI boundary.
- The outbox is decoupled from request deletion; a bounded worker quarantines
  after five failures and `fv outbox` can requeue with the same event id.
- Cached response bodies expire at 24 h; traces/idempotency/outbox have separate
  retention. A late successful commit returns 504 without choices.
