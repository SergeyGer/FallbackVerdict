# ADR 0004 — Fail closed and parse model output strictly

- **Status:** Accepted
- **Date:** 2026-12-28
- **Context:** Provider output is untrusted data. It may contain JSON-like prose,
  duplicate keys, non-finite numbers, invented citations, extra instructions or
  content that looks valid but answers a different obligation. Streaming cannot
  withdraw a rejected prefix.
- **Decision:** Parse exactly one strict JSON object, reject duplicate keys,
  non-finite constants, trailing content and extra fields, and never execute
  output. The API has no token streaming. Explicit abstention, provider safety
  refusal, loss of authorisation and validator outage end the request without
  fallback. Terminal state and the outbox event commit before a choice is
  written. Persistence or verifier failure returns 503 and withholds success.
- **Consequences:** Some otherwise useful model outputs are rejected for being
  unparsable or non-strict; callers receive typed failures. The request guard
  limits the decoded request to 16 KiB and adapters limit provider content to
  8 KiB. The cost is a small false-negative rate in exchange for no unchecked
  bytes reaching the client.
