# ADR 0010 — Response, trace and outbox lifecycle

- **Status:** Accepted
- **Date:** 2026-12-29
- **Context:** Preview.1 kept cached response bodies for 25 hours, excluded
  persistence time from the deadline, and allowed request deletion to cascade
  pending outbox events. A late successful commit could still return 200 and a
  provider could be recalled on replay.
- **Decision:**
  - Persistence is inside the deadline. After the store commit, the orchestrator
    rechecks elapsed time; a late terminal state/outbox becomes 504 with no
    `choices`, consistent trace/event and idempotent 504 replay. No provider call
    is made on replay.
  - Cached response bodies/headers expire at 24 hours; traces, idempotency and
    outbox metadata have separate 7-day retention. Cleanup runs on startup and a
    periodic task independent of the outbox worker and survives restart.
  - Outbox events do not cascade with request deletion. The worker makes at most
    five delivery attempts, quarantines the event, and the operator can requeue
    it without changing `event_id`; no model recall.
  - Storage failure remains fail-closed (503); request deletion cannot silently
    drop a pending event.
- **Consequences:** Traces can outlive bodies but not vice versa. Operators need
  a quarantine requeue path; diagnostics expose quarantined counts without
  exposing event payloads.
