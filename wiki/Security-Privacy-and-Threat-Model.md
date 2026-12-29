# Security, privacy and threat model

The repository threat model is maintained in
[`docs/threat-model.md`](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/threat-model.md).
This page summarises the decisions that affect reviewers and operators.

## Trust boundaries

1. **Client → gateway:** headers and JSON body are untrusted. Bearer auth,
   16 KiB body guard, one user message, strict JSON, no tools/URLs/system
   prompts, no client-selected providers or policies.
2. **Gateway → provider:** only configured, allowlisted providers receive
   server-built prompts and the exact source. No redirects or environment
   proxies are followed (`trust_env=False`); provider selection cannot be
   influenced by the client. Responses are capped at 8 KiB.
3. **Provider → gateway:** model text is untrusted data. Strict JSON parsing and
   allowlisted fields prevent arbitrary instructions from becoming accepted
   answers; no output is executed.
4. **Gateway → store:** SQLite WAL, mode 0600, single-host writes with
   `BEGIN IMMEDIATE`; trace reads are owner/operator scoped.
5. **Public proof → reviewer:** checksums, recomputed expected verdict and
   deterministic report; no wall-clock IDs in the comparison digest.
6. **Forks/PRs → CI:** read-only permissions, no action secrets, pinned actions,
   CODEOWNERS, required checks, CodeQL.

## What may leave the host

- Default profile: **nothing**. Fixture adapters load local JSON; the gateway
  binds `127.0.0.1`.
- Opt-in remote profile: only exact matches in the bundled synthetic catalogue
  may use a remote provider. A header claiming synthetic status is ignored.
- Remote providers must be in the egress allowlist, have a configured key
  environment variable, a positive external budget and an allowed destination.
  The local Ollama profile is loopback/local-network only.
- No telemetry leaves the host. Outbox export is explicit and redacted.

## Secrets

- `.git-token`, `.env`, `.env.*`, local SQLite data and build output are ignored.
- Tokens are configured by environment (`FV_API_TOKEN`, `FV_OPERATOR_TOKEN` or
  `FV_API_TOKENS`) and loaded as `SecretStr`. Caller IDs are hashes.
- Provider keys are referenced by environment variable name only; they are not
  written to config, SQLite, reports or traces.
- Logs never include raw tokens, provider bodies or source content. Uvicorn
  access logs record paths/status, not headers/body.
- CI uses no provider credentials. Fork PRs receive read-only tokens and no
  secrets. `.git-token` is never uploaded to Actions.
- Secret scanning and push protection are enabled at repository level; rotating
  an exposed token at the issuer is mandatory, not optional.
- The trusted promotion job runs from the protected base with only `contents:
  read`, no secrets, and `unshare -n`. Candidate code is never installed or
  executed: only `config/` is extracted as data, after rejecting non-config
  paths and symlinks. The candidate active snapshot must already exist in
  protected evidence.
- GitHub's default public-repository `pull_request_target` block is handled by a
  repository Actions policy scoped to `.github/workflows/trusted.yml` (events
  `pull_request_target` and `workflow_dispatch` only). The workflow checks out
  only the base.
- Evaluator, threshold, evidence, test, schema and workflow changes require the
  owner `sensitive-reviewed` label. With one maintainer this is self-attestation,
  not independent review. `CODEOWNERS` auto-requests review but cannot supply a
  second approver for a sole maintainer.
- Disclosed bootstrap exception: PR #8 repaired the initial trusted gate and was
  merged under a temporary repository-role admin bypass because its own base
  Compare was broken; the bypass was removed immediately and the ruleset has no
  bypass actors. No policy or acceptance criterion was approved under it.

## Redaction and privacy

`GET /v1/traces/{id}` returns a redacted timeline: task, policy, provider/model,
checks, usage, cost, timings, reservations and outbox metadata. It excludes
source text, raw model output, answers, caller IDs, Idempotency-Keys and tokens.
CI/Studio evidence is derived from synthetic fixtures only. Public teaching
labels are intentionally visible and must never be used as a holdout.

## Response, trace and outbox retention

- Cached response bodies/headers expire at **24 h**; traces, idempotency and
  outbox metadata have a separate **7-day** retention. Cleanup runs on startup
  and on a periodic task independent of the outbox worker and survives restart.
- Outbox events are decoupled from request deletion. The worker attempts at most
  five deliveries, then quarantines the event; the operator can requeue it with
  the same `event_id`. Replay never recalls a model.
- A late successful commit becomes 504 with no choices and a consistent
  trace/event; an idempotent replay returns 504 without provider calls.
- Storage failure stays fail-closed (503); request deletion cannot silently drop
  a pending event.

## Failure and race controls

- **Idempotency:** atomic insert before dispatch; same key/body replays; different
  body conflicts; unfinished duplicates never provoke a second dispatch.
- **Crash:** startup recovery marks unresolved requests/attempts UNKNOWN and
  retains reservations; no blind reissue. Exactly-once provider billing is not
  guaranteed.
- **Budget:** upper-bound reservation and attempt intent commit in one
  transaction; failed calls/timeouts are charged or retained, not free.
- **Capacity/circuit:** bounded queue, one local generation per model, five
  transport failures open a 30 s circuit with one probe.
- **Validator outage:** 503; never restore P after F validator outage.
- **Persistence loss:** 503; success is not served unless terminal state and
  outbox commit together.
- **Override:** unknown config keys, duplicate YAML keys and alias cycles fail
  startup; fixed runtime limits remain non-configurable.

## Residual risk

- Single-host SQLite and in-memory concurrency/circuit state do not give
  multi-replica or multi-region consistency.
- A process may be killed after a provider call but before commit; reconciliation
  is manual. No exactly-once charge guarantee.
- Host/container users with filesystem access can read the SQLite file and
  prompts; host access control and disk encryption are deployment controls.
- The four teaching cases and their labels are public by design. The
  deterministic development/acceptance corpus and safety controls exist; the
  acceptance split is not opened and the final 120-case study is **NOT RUN**. A
  development smoke pilot is published and is BLOCK on a safety control.
- The `sensitive-reviewed` label is a single-maintainer self-attestation. A
  second reviewer should be added before stable release.
- The temporary bootstrap bypass used to repair PR #8 is disclosed; the ruleset
  now has no bypass actors. The event policy allows a protected-base workflow
  that treats candidate code as data; it should be reviewed when the workflow
  changes.
- The optional cloud and shadow pipelines are not implemented/wired.
- No third-party security audit is implied.

## Reporting

Use the repository's private **Security → Advisories → Report a vulnerability**
flow. Include the commit, reproduction and minimal evidence. Do not paste
customer data, `.git-token` contents or provider keys. See
[`SECURITY.md`](https://github.com/SergeyGer/FallbackVerdict/blob/main/SECURITY.md).

Useful references: OWASP Top 10 for LLM Applications, OWASP API Security Top 10,
GitHub Actions secure-use guidance. See also
[Operations and rollback](Operations-and-Rollback).
