# ADR 0003 — SQLite WAL, atomic reservations and UNKNOWN attempts

- **Status:** Accepted
- **Date:** 2026-12-28
- **Context:** The local gateway needs idempotency, request/attempt tracing,
  spending limits, crash recovery and a durable event outbox without requiring
  a cloud account. Exactly-once provider billing cannot be guaranteed across a
  network failure, so the design must fail closed rather than guess.
- **Decision:** Use one SQLite database in WAL mode on a single host. Enter
  request and attempt intent before external I/O; reserve an upper cost bound in
  the same transaction; settle actual usage when known and retain the reservation
  when unknown. Commit terminal state and the outbox event in one transaction.
  On startup, incomplete requests are marked UNKNOWN, their dispatched attempts
  become UNKNOWN and reservations are retained. A duplicate idempotency key does
  not reissue an unresolved attempt.
- **Consequences:** The gateway is single-host for v1.0. Idempotency is scoped to
  the caller and key for 24 hours; trace history is retained for seven days by
  default. A provider charge may need operator reconciliation after a timeout or
  crash. The outbox worker can be restarted independently and leaves local replay
  operational if it fails.
