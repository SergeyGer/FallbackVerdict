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

## Redaction and privacy

`GET /v1/traces/{id}` returns a redacted timeline: task, policy, provider/model,
checks, usage, cost, timings, reservations and outbox metadata. It excludes
source text, raw model output, answers, caller IDs, Idempotency-Keys and tokens.
CI/Studio evidence is derived from synthetic fixtures only. Public teaching
labels are intentionally visible and must never be used as a holdout.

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
- The four teaching cases and their labels are public by design. The 120-case
  acceptance study and safety controls are not present in this preview.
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
