# Threat model

## Assets

- Synthetic source blocks and their independent labels/severity.
- Provider API keys, gateway bearer tokens and Idempotency-Key values.
- Policy snapshots, routing configuration, price cards and release thresholds.
- Local SQLite history (requests, attempts, reservations, traces, outbox).
- Public report integrity and the four-case fixture checksums.

## Trust boundaries

| Boundary | Untrusted input | Control |
| --- | --- | --- |
| Client → gateway | Headers, JSON body, source lines | Loopback bind, bearer auth, 16 KiB guard, strict JSON, one user message, no tools/URLs/system prompts, schema validation |
| Gateway → provider | Server-side prompt + exact source | Provider allowlist, no client endpoint selection, 8 KiB output cap, no SDK retries, response normalisation |
| Provider → gateway | Output text, usage, refusal signal | Untrusted data; strict parse, field allowlist, runtime checks, no execution |
| Gateway → local store | Trace metadata, reservations | WAL store, `BEGIN IMMEDIATE`, 0600 DB, redacted trace reads, owner/operator scoping |
| Public proof → reviewer | Frozen evidence files | SHA-256 checksums, expected verdict/reasons, deterministic report, no wall-clock run IDs |
| Forks/PRs → CI | Unreviewed code or data | Read-only workflow permissions, no provider credentials, CODEOWNERS, ruleset-required checks |

## Threats and mitigations

- **Prompt injection in source lines:** treated as data; strict output schema
  and field allowlists mean instructions cannot become accepted fields; no tools
  or code execution; URLs rejected.
- **Wrong-obligation citation (C014):** runtime check cannot read intent;
  independent labels fail the answer and block the candidate. Check vs label is
  surfaced in the report, explain output and Studio.
- **Malformed or duplicate JSON:** duplicate keys, non-finite constants, trailing
  content, extra fields and booleans posing as integers are rejected before a
  response is served.
- **Provider body leakage:** adapter errors carry normalised codes and generic
  detail; traces contain no raw outputs or source; logs never include tokens or
  raw provider bodies.
- **Cross-tenant trace reads:** owner tokens see only their own traces; operators
  can read all; others receive 404. Caller IDs are hashes, not raw tokens.
- **Idempotency replay / double billing:** atomic idempotency insert before
  dispatch; duplicate bodies replay saved responses; different bodies return
  409; unresolved attempts become UNKNOWN and are never re-dispatched.
- **Budget race:** reservations against request, daily and external caps happen
  atomically with attempt intent. Failed attempts and timeouts retain cost
  information rather than becoming free.
- **Provider outage / circuit:** bounded queue, one active slot per local model,
  circuit after five transport failures, one half-open probe, at most one
  alternation, no third attempt.
- **Persistence loss:** admission, attempt intent and terminal commit fail
  closed with 503; terminal success is never written before state+outbox commit.
- **Evidence tampering:** payload checksums and recomputation of the full report;
  changing labels, expected report or manifest is detected by verify/CI.
- **Secret leakage:** `.git-token`, `.env` and local data are ignored; provider
  keys live in environment variables; fork PRs receive no action secrets;
  push protection and secret scanning are enabled at repository level.
- **Supply chain:** dependencies pinned; GitHub Actions pinned to commit SHAs;
  Dependabot; CodeQL scanning; CodeQL and CI required to merge.

## Residual risks

- No exactly-once provider billing guarantee across a network failure; an
  operator may need to reconcile a UNKNOWN attempt.
- Single-host SQLite and in-memory circuit/capacity state do not provide
  multi-region or multi-replica consistency.
- The local store and prompt contents are readable by the host user/container
  runtime; disk encryption and host access control are deployment responsibilities.
- Public fixture labels are visible by design; they must not be reused as a
  measured holdout.
- The 120-case real CPU capture study, optional cloud profile and usability study
  are **NOT RUN** in this preview; no claim is made for those profiles.

See OWASP Top 10 for LLM Applications and the OWASP API Security Top 10 for
background guidance. No security assessment of production infrastructure is
implied.
