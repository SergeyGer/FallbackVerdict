"""SQLite WAL local store: idempotency, attempts, reservations, traces and outbox."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fallback_verdict.utils import canonical_json, utc_day

SCHEMA_VERSION = "2"


class StoreError(RuntimeError):
    """The local durable store could not complete an operation."""


@dataclass(frozen=True)
class SavedResponse:
    http_status: int
    body: dict[str, Any]
    headers: dict[str, str]


@dataclass(frozen=True)
class Admission:
    kind: Literal["new", "replay", "conflict", "in_progress", "unknown"]
    trace_id: str
    response: SavedResponse | None = None
    policy_id: str | None = None
    policy_digest: str | None = None
    request_state: str | None = None
    message: str | None = None


@dataclass(frozen=True)
class TerminalRecord:
    """A complete terminal response used when persistence time exhausts the deadline."""

    http_status: int
    body: dict[str, Any]
    headers: dict[str, str]
    terminal_code: str
    reason_code: str
    served_by: str


@dataclass(frozen=True)
class AttemptStart:
    ok: bool
    reason: str | None = None
    attempt_id: str | None = None
    reservation_id: str | None = None
    reserved_microusd: int = 0
    external: bool = False
    request_committed_microusd: int = 0
    day_committed_microusd: int = 0
    external_committed_microusd: int = 0


OUTBOX_TABLE_SQL = """
                CREATE TABLE IF NOT EXISTS outbox (
                    event_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    delivered_at REAL,
                    delivery_attempts INTEGER NOT NULL DEFAULT 0,
                    first_failed_at REAL,
                    last_failed_at REAL,
                    last_error TEXT,
                    quarantined_at REAL,
                    UNIQUE(trace_id, sequence)
                );
                """


def _iso(timestamp: float | None) -> str | None:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, tz=UTC).isoformat().replace("+00:00", "Z")


class SQLiteStore:
    """Single-host SQLite store with atomic budget reservations and an outbox.

    All mutations use ``BEGIN IMMEDIATE``. A process-wide lock serialises access
    from async handlers, and SQLite WAL allows the optional separate worker to
    read and update outbox rows on the same host.
    """

    def __init__(
        self,
        db_path: str | Path,
        *,
        idempotency_ttl_hours: int = 24,
        trace_retention_days: int = 7,
        event_retention_days: int = 7,
        quarantine_retention_days: int = 30,
    ) -> None:
        self.db_path = Path(db_path)
        self.idempotency_ttl_seconds = idempotency_ttl_hours * 3600
        self.trace_retention_seconds = trace_retention_days * 86400
        self.event_retention_seconds = event_retention_days * 86400
        self.quarantine_retention_seconds = quarantine_retention_days * 86400
        self._lock = threading.RLock()
        self._closed = False
        self.db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self._conn = sqlite3.connect(
                str(self.db_path),
                timeout=5.0,
                isolation_level=None,
                check_same_thread=False,
            )
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass
            self._init_schema()
        except sqlite3.Error as exc:
            raise StoreError(f"cannot initialise local store {self.db_path}: {exc}") from exc

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self._closed:
                raise StoreError("local store is closed")
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                yield self._conn
                self._conn.execute("COMMIT")
            except sqlite3.Error as exc:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise StoreError(f"local store transaction failed: {exc}") from exc
            except Exception:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self._closed:
                raise StoreError("local store is closed")
            yield self._conn

    def _init_schema(self) -> None:
        with self._read() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS requests (
                    trace_id TEXT PRIMARY KEY,
                    caller_id TEXT NOT NULL,
                    task TEXT NOT NULL,
                    policy_id TEXT NOT NULL,
                    policy_digest TEXT NOT NULL,
                    request_digest TEXT NOT NULL,
                    state TEXT NOT NULL,
                    terminal_code TEXT,
                    reason_code TEXT,
                    http_status INTEGER,
                    served_by TEXT,
                    response_json TEXT,
                    response_headers_json TEXT,
                    elapsed_ms INTEGER,
                    deadline_ms INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    completed_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_requests_caller_created
                    ON requests(caller_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_requests_created
                    ON requests(created_at);
                CREATE TABLE IF NOT EXISTS idempotency (
                    caller_id TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    trace_id TEXT NOT NULL REFERENCES requests(trace_id) ON DELETE CASCADE,
                    request_digest TEXT NOT NULL,
                    policy_id TEXT NOT NULL,
                    policy_digest TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    PRIMARY KEY (caller_id, idem_key)
                );
                CREATE INDEX IF NOT EXISTS idx_idempotency_expires
                    ON idempotency(expires_at);
                CREATE TABLE IF NOT EXISTS attempts (
                    attempt_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL REFERENCES requests(trace_id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    lane TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    model_revision TEXT NOT NULL,
                    prompt_digest TEXT NOT NULL,
                    state TEXT NOT NULL,
                    started_at REAL NOT NULL,
                    finished_at REAL,
                    elapsed_ms INTEGER,
                    http_status INTEGER,
                    check_code TEXT,
                    check_codes_json TEXT,
                    check_detail TEXT,
                    outcome TEXT,
                    usage_json TEXT,
                    usage_state TEXT,
                    cost_microusd INTEGER,
                    price_revision TEXT,
                    UNIQUE(trace_id, ordinal)
                );
                CREATE INDEX IF NOT EXISTS idx_attempts_trace
                    ON attempts(trace_id, ordinal);
                CREATE TABLE IF NOT EXISTS reservations (
                    reservation_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL REFERENCES requests(trace_id) ON DELETE CASCADE,
                    attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
                    provider TEXT NOT NULL,
                    day TEXT NOT NULL,
                    reserved_microusd INTEGER NOT NULL,
                    actual_microusd INTEGER,
                    state TEXT NOT NULL,
                    external INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    settled_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_reservations_trace
                    ON reservations(trace_id);
                CREATE INDEX IF NOT EXISTS idx_reservations_day
                    ON reservations(day);
                CREATE TABLE IF NOT EXISTS outbox (
                    event_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    delivered_at REAL,
                    delivery_attempts INTEGER NOT NULL DEFAULT 0,
                    first_failed_at REAL,
                    last_failed_at REAL,
                    last_error TEXT,
                    quarantined_at REAL,
                    UNIQUE(trace_id, sequence)
                );
                """
            )
            existing = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?)",
                    (SCHEMA_VERSION,),
                )
            elif existing["value"] == "1":
                self._migrate_outbox_v1(conn)
                conn.execute(
                    "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'",
                    (SCHEMA_VERSION,),
                )
            elif existing["value"] != SCHEMA_VERSION:
                raise StoreError(
                    f"unsupported local store schema {existing['value']!r}; expected {SCHEMA_VERSION!r}"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_outbox_delivery "
                "ON outbox(delivered_at, quarantined_at, created_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_outbox_quarantine ON outbox(quarantined_at)"
            )

    def _migrate_outbox_v1(self, conn: sqlite3.Connection) -> None:
        """Decouple old outbox rows from request deletion and add delivery state."""

        columns = {row["name"] for row in conn.execute("PRAGMA table_info(outbox)").fetchall()}
        if "quarantined_at" in columns:
            return
        conn.execute("PRAGMA foreign_keys=OFF")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DROP INDEX IF EXISTS idx_outbox_pending")
            conn.execute("ALTER TABLE outbox RENAME TO outbox_v1")
            conn.execute(OUTBOX_TABLE_SQL)
            conn.execute(
                """
                INSERT INTO outbox(
                    event_id, trace_id, sequence, kind, schema_version, payload_json,
                    created_at, delivered_at
                )
                SELECT event_id, trace_id, sequence, kind, schema_version, payload_json,
                       created_at, delivered_at
                FROM outbox_v1
                """
            )
            conn.execute("DROP TABLE outbox_v1")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_outbox_delivery "
                "ON outbox(delivered_at, quarantined_at, created_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_outbox_quarantine ON outbox(quarantined_at)"
            )
            conn.execute("COMMIT")
        except sqlite3.Error:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            try:
                conn.execute("PRAGMA foreign_keys=ON")
            except sqlite3.Error:
                pass

    # ------------------------------------------------------------------ admission
    def begin_request(
        self,
        *,
        trace_id: str,
        caller_id: str,
        idempotency_key: str,
        request_digest: str,
        policy_id: str,
        policy_digest: str,
        task: str,
        deadline_ms: int,
        now: float | None = None,
    ) -> Admission:
        moment = time.time() if now is None else now
        expires_at = moment + self.idempotency_ttl_seconds
        with self._transaction() as conn:
            row = conn.execute(
                """
                SELECT i.trace_id, i.request_digest, i.policy_id, i.policy_digest, i.expires_at,
                       r.state, r.http_status, r.response_json, r.response_headers_json,
                       r.completed_at
                FROM idempotency i JOIN requests r ON r.trace_id = i.trace_id
                WHERE i.caller_id = ? AND i.idem_key = ?
                """,
                (caller_id, idempotency_key),
            ).fetchone()
            if row is not None and row["expires_at"] > moment:
                if row["request_digest"] != request_digest:
                    return Admission(
                        kind="conflict",
                        trace_id=row["trace_id"],
                        policy_id=row["policy_id"],
                        policy_digest=row["policy_digest"],
                        request_state=row["state"],
                        message="Idempotency-Key was already used for a different request body.",
                    )
                if row["state"] == "completed":
                    response = self._saved_response(
                        row["http_status"], row["response_json"], row["response_headers_json"]
                    )
                    return Admission(
                        kind="replay",
                        trace_id=row["trace_id"],
                        response=response,
                        policy_id=row["policy_id"],
                        policy_digest=row["policy_digest"],
                        request_state=row["state"],
                    )
                return Admission(
                    kind="unknown" if row["state"] == "unknown" else "in_progress",
                    trace_id=row["trace_id"],
                    policy_id=row["policy_id"],
                    policy_digest=row["policy_digest"],
                    request_state=row["state"],
                    message=(
                        "The original request has an unresolved attempt; reconciliation is required."
                        if row["state"] == "unknown"
                        else "The original request is still in progress."
                    ),
                )
            if row is not None:
                # Expired idempotency window: free the key, retain trace history.
                conn.execute(
                    "DELETE FROM idempotency WHERE caller_id = ? AND idem_key = ?",
                    (caller_id, idempotency_key),
                )
            conn.execute(
                """
                INSERT INTO requests(
                    trace_id, caller_id, task, policy_id, policy_digest, request_digest,
                    state, deadline_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'admitted', ?, ?)
                """,
                (trace_id, caller_id, task, policy_id, policy_digest, request_digest, deadline_ms, moment),
            )
            conn.execute(
                """
                INSERT INTO idempotency(
                    caller_id, idem_key, trace_id, request_digest, policy_id, policy_digest,
                    created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (caller_id, idempotency_key, trace_id, request_digest, policy_id, policy_digest, moment, expires_at),
            )
        return Admission(kind="new", trace_id=trace_id, policy_id=policy_id, policy_digest=policy_digest)

    @staticmethod
    def _saved_response(http_status: Any, response_json: Any, headers_json: Any) -> SavedResponse:
        if type(http_status) is not int or not isinstance(response_json, str) or not isinstance(headers_json, str):
            raise StoreError("stored response is incomplete")
        try:
            body = json.loads(response_json)
            headers = json.loads(headers_json)
        except json.JSONDecodeError as exc:
            raise StoreError("stored response is not valid JSON") from exc
        if not isinstance(body, dict) or not isinstance(headers, dict):
            raise StoreError("stored response has an invalid shape")
        return SavedResponse(
            http_status=http_status,
            body=body,
            headers={str(key): str(value) for key, value in headers.items()},
        )

    # ------------------------------------------------------------------ attempts
    def _committed(self, conn: sqlite3.Connection, *, trace_id: str | None = None, day: str | None = None, external_only: bool = False) -> int:
        clauses: list[str] = []
        params: list[Any] = []
        if trace_id is not None:
            clauses.append("trace_id = ?")
            params.append(trace_id)
        if day is not None:
            clauses.append("day = ?")
            params.append(day)
        if external_only:
            clauses.append("external = 1")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        row = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN state = 'settled' THEN COALESCE(actual_microusd, reserved_microusd) "
            "WHEN state = 'released' THEN 0 ELSE reserved_microusd END), 0) AS committed FROM reservations" + where,
            params,
        ).fetchone()
        return int(row["committed"])

    def start_attempt(
        self,
        *,
        trace_id: str,
        ordinal: int,
        lane: str,
        provider: str,
        model: str,
        model_revision: str,
        prompt_digest: str,
        reserved_microusd: int,
        external: bool,
        request_limit_microusd: int,
        daily_limit_microusd: int,
        external_limit_microusd: int,
        now: float | None = None,
    ) -> AttemptStart:
        if reserved_microusd < 0:
            raise StoreError("reservation cannot be negative")
        moment = time.time() if now is None else now
        day = utc_day(moment)
        attempt_id = "att_" + uuid.uuid4().hex
        reservation_id = "res_" + uuid.uuid4().hex
        with self._transaction() as conn:
            request = conn.execute("SELECT state FROM requests WHERE trace_id = ?", (trace_id,)).fetchone()
            if request is None:
                raise StoreError(f"request {trace_id!r} does not exist")
            if request["state"] not in {"admitted", "attempting"}:
                return AttemptStart(ok=False, reason="REQUEST_NOT_ACTIVE")
            request_committed = self._committed(conn, trace_id=trace_id)
            day_committed = self._committed(conn, day=day)
            external_committed = self._committed(conn, trace_id=trace_id, external_only=True) if external else 0
            if request_committed + reserved_microusd > request_limit_microusd:
                return AttemptStart(
                    ok=False,
                    reason="REQUEST_BUDGET",
                    request_committed_microusd=request_committed,
                    day_committed_microusd=day_committed,
                    external_committed_microusd=external_committed,
                )
            if day_committed + reserved_microusd > daily_limit_microusd:
                return AttemptStart(
                    ok=False,
                    reason="DAILY_BUDGET",
                    request_committed_microusd=request_committed,
                    day_committed_microusd=day_committed,
                    external_committed_microusd=external_committed,
                )
            if external and external_committed + reserved_microusd > external_limit_microusd:
                return AttemptStart(
                    ok=False,
                    reason="EXTERNAL_BUDGET",
                    request_committed_microusd=request_committed,
                    day_committed_microusd=day_committed,
                    external_committed_microusd=external_committed,
                )
            conn.execute(
                """
                INSERT INTO attempts(
                    attempt_id, trace_id, ordinal, lane, provider, model, model_revision,
                    prompt_digest, state, started_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'dispatched', ?)
                """,
                (attempt_id, trace_id, ordinal, lane, provider, model, model_revision, prompt_digest, moment),
            )
            conn.execute(
                """
                INSERT INTO reservations(
                    reservation_id, trace_id, attempt_id, provider, day, reserved_microusd,
                    actual_microusd, state, external, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, 'reserved', ?, ?)
                """,
                (reservation_id, trace_id, attempt_id, provider, day, reserved_microusd, int(external), moment),
            )
            conn.execute("UPDATE requests SET state = 'attempting' WHERE trace_id = ?", (trace_id,))
        return AttemptStart(
            ok=True,
            attempt_id=attempt_id,
            reservation_id=reservation_id,
            reserved_microusd=reserved_microusd,
            external=external,
            request_committed_microusd=request_committed,
            day_committed_microusd=day_committed,
            external_committed_microusd=external_committed,
        )

    def finish_attempt(
        self,
        *,
        attempt_id: str,
        state: str,
        outcome: str,
        check_code: str,
        check_codes: list[str],
        check_detail: str,
        elapsed_ms: int,
        http_status: int | None,
        usage: dict[str, Any] | None,
        usage_state: str,
        price_revision: str | None,
        actual_cost_microusd: int | None,
        settlement: Literal["settle", "retain", "release"],
        now: float | None = None,
    ) -> None:
        moment = time.time() if now is None else now
        with self._transaction() as conn:
            attempt = conn.execute("SELECT * FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchone()
            if attempt is None:
                raise StoreError(f"attempt {attempt_id!r} does not exist")
            if attempt["state"] != "dispatched":
                raise StoreError(f"attempt {attempt_id!r} is already {attempt['state']!r}")
            reservation = conn.execute("SELECT * FROM reservations WHERE attempt_id = ?", (attempt_id,)).fetchone()
            if reservation is None:
                raise StoreError(f"attempt {attempt_id!r} has no reservation")
            reserved = int(reservation["reserved_microusd"])
            if settlement == "settle":
                if actual_cost_microusd is None:
                    raise StoreError("actual cost is required to settle a reservation")
                if actual_cost_microusd > reserved:
                    raise StoreError(
                        f"actual cost {actual_cost_microusd} exceeds reserved upper bound {reserved} for {provider_or_attempt(attempt)}"
                    )
                res_state, actual, attempt_cost = "settled", actual_cost_microusd, actual_cost_microusd
            elif settlement == "retain":
                res_state, actual, attempt_cost = "retained", None, None
            elif settlement == "release":
                res_state, actual, attempt_cost = "released", 0, 0
            else:
                raise StoreError(f"unsupported settlement {settlement!r}")
            conn.execute(
                """
                UPDATE attempts SET state = ?, outcome = ?, check_code = ?, check_codes_json = ?,
                    check_detail = ?, elapsed_ms = ?, http_status = ?, usage_json = ?, usage_state = ?,
                    cost_microusd = ?, price_revision = ?, finished_at = ?
                WHERE attempt_id = ?
                """,
                (
                    state,
                    outcome,
                    check_code,
                    canonical_json(check_codes),
                    check_detail,
                    elapsed_ms,
                    http_status,
                    canonical_json(usage) if usage is not None else None,
                    usage_state,
                    attempt_cost,
                    price_revision,
                    moment,
                    attempt_id,
                ),
            )
            conn.execute(
                "UPDATE reservations SET state = ?, actual_microusd = ?, settled_at = ? WHERE attempt_id = ?",
                (res_state, actual, moment, attempt_id),
            )

    # ------------------------------------------------------------------ completion
    def complete_request(
        self,
        *,
        trace_id: str,
        http_status: int,
        response: dict[str, Any],
        headers: dict[str, str],
        terminal_code: str,
        reason_code: str,
        served_by: str,
        elapsed_ms: int,
        now: float | None = None,
        now_fn: Callable[[], float] | None = None,
        deadline_ms: int | None = None,
        elapsed_fn: Callable[[], int] | None = None,
        late: TerminalRecord | None = None,
    ) -> str:
        """Commit the terminal state and its single outbox event.

        When ``late`` is supplied, persistence time is included in the deadline:
        the store re-checks elapsed time immediately before writing and again
        after the commit. If the deadline has been exhausted, the terminal state,
        stored body and outbox event are all 504 with no completion content.
        """

        moment = now_fn() if now_fn is not None else (time.time() if now is None else now)
        event_id = "evt_" + uuid.uuid4().hex

        def deadline_exhausted() -> bool:
            return (
                late is not None
                and deadline_ms is not None
                and elapsed_fn is not None
                and elapsed_fn() >= deadline_ms
            )

        with self._lock:
            late_chosen = deadline_exhausted()
            if late_chosen and late is not None:
                commit = late
                commit_elapsed = elapsed_fn() if elapsed_fn is not None else elapsed_ms
            else:
                commit = TerminalRecord(
                    http_status=http_status,
                    body=response,
                    headers=headers,
                    terminal_code=terminal_code,
                    reason_code=reason_code,
                    served_by=served_by,
                )
                commit_elapsed = elapsed_ms
            with self._transaction() as conn:
                request = conn.execute("SELECT state FROM requests WHERE trace_id = ?", (trace_id,)).fetchone()
                if request is None:
                    raise StoreError(f"request {trace_id!r} does not exist")
                if request["state"] == "completed":
                    raise StoreError(f"request {trace_id!r} is already completed")
                conn.execute(
                    """
                    UPDATE requests SET state = 'completed', terminal_code = ?, reason_code = ?,
                        http_status = ?, served_by = ?, response_json = ?, response_headers_json = ?,
                        elapsed_ms = ?, completed_at = ?
                    WHERE trace_id = ?
                    """,
                    (
                        commit.terminal_code,
                        commit.reason_code,
                        commit.http_status,
                        commit.served_by,
                        canonical_json(commit.body),
                        canonical_json(commit.headers),
                        commit_elapsed,
                        moment,
                        trace_id,
                    ),
                )
                payload = self._outbox_payload(
                    trace_id=trace_id,
                    http_status=commit.http_status,
                    terminal_code=commit.terminal_code,
                    reason_code=commit.reason_code,
                    served_by=commit.served_by,
                    elapsed_ms=commit_elapsed,
                )
                sequence = conn.execute(
                    "SELECT COALESCE(MAX(sequence), 0) + 1 AS next FROM outbox WHERE trace_id = ?", (trace_id,)
                ).fetchone()["next"]
                conn.execute(
                    """
                    INSERT INTO outbox(event_id, trace_id, sequence, kind, schema_version, payload_json, created_at)
                    VALUES (?, ?, ?, 'request.completed', '1.0', ?, ?)
                    """,
                    (event_id, trace_id, sequence, canonical_json(payload), moment),
                )

            # The pre-write check catches a slow caller; the post-commit check
            # catches a slow SQLite commit. A late primary result is corrected
            # in one transaction with the same event_id, before this method
            # releases the store lock or returns to the HTTP layer.
            if not late_chosen and late is not None and deadline_exhausted():
                correction_elapsed = elapsed_fn() if elapsed_fn is not None else elapsed_ms
                correction_moment = now_fn() if now_fn is not None else moment
                with self._transaction() as conn:
                    conn.execute(
                        """
                        UPDATE requests SET terminal_code = ?, reason_code = ?, http_status = ?,
                            served_by = ?, response_json = ?, response_headers_json = ?,
                            elapsed_ms = ?, completed_at = ?
                        WHERE trace_id = ?
                        """,
                        (
                            late.terminal_code,
                            late.reason_code,
                            late.http_status,
                            late.served_by,
                            canonical_json(late.body),
                            canonical_json(late.headers),
                            correction_elapsed,
                            correction_moment,
                            trace_id,
                        ),
                    )
                    payload = self._outbox_payload(
                        trace_id=trace_id,
                        http_status=late.http_status,
                        terminal_code=late.terminal_code,
                        reason_code=late.reason_code,
                        served_by=late.served_by,
                        elapsed_ms=correction_elapsed,
                    )
                    conn.execute(
                        "UPDATE outbox SET payload_json = ? WHERE event_id = ?",
                        (canonical_json(payload), event_id),
                    )
        return event_id

    def _outbox_payload(
        self,
        *,
        trace_id: str,
        http_status: int,
        terminal_code: str,
        reason_code: str,
        served_by: str,
        elapsed_ms: int,
    ) -> dict[str, Any]:
        with self._read() as conn:
            request = conn.execute("SELECT * FROM requests WHERE trace_id = ?", (trace_id,)).fetchone()
            if request is None:
                raise StoreError(f"request {trace_id!r} does not exist")
            attempts = conn.execute(
                "SELECT * FROM attempts WHERE trace_id = ? ORDER BY ordinal", (trace_id,)
            ).fetchall()
            reservations = conn.execute(
                "SELECT * FROM reservations WHERE trace_id = ? ORDER BY created_at", (trace_id,)
            ).fetchall()
        cost = self._cost_summary(attempts, reservations)
        return {
            "trace_id": trace_id,
            "task": request["task"],
            "policy_id": request["policy_id"],
            "policy_digest": request["policy_digest"],
            "terminal_code": terminal_code,
            "reason_code": reason_code,
            "http_status": http_status,
            "served_by": served_by,
            "elapsed_ms": elapsed_ms,
            "deadline_ms": request["deadline_ms"],
            "attempts": [
                {
                    "attempt_id": row["attempt_id"],
                    "ordinal": row["ordinal"],
                    "lane": row["lane"],
                    "provider": row["provider"],
                    "model": row["model"],
                    "model_revision": row["model_revision"],
                    "prompt_digest": row["prompt_digest"],
                    "elapsed_ms": row["elapsed_ms"],
                    "check_code": row["check_code"],
                    "check_codes": json.loads(row["check_codes_json"]) if row["check_codes_json"] else [],
                    "outcome": row["outcome"],
                    "usage_state": row["usage_state"],
                    "cost_microusd": row["cost_microusd"],
                    "price_revision": row["price_revision"],
                }
                for row in attempts
            ],
            "reservations": [
                {
                    "reservation_id": row["reservation_id"],
                    "provider": row["provider"],
                    "reserved_microusd": row["reserved_microusd"],
                    "actual_microusd": row["actual_microusd"],
                    "state": row["state"],
                    "external": bool(row["external"]),
                }
                for row in reservations
            ],
            "cost": cost,
        }

    @staticmethod
    def _cost_summary(attempts: list[sqlite3.Row], reservations: list[sqlite3.Row]) -> dict[str, Any]:
        settled = 0
        reserved_open = 0
        unresolved = False
        for reservation in reservations:
            state = reservation["state"]
            if state in {"settled", "released"}:
                settled += int(reservation["actual_microusd"] or 0)
            else:
                reserved_open += int(reservation["reserved_microusd"])
                unresolved = True
        if any(attempt["state"] == "unknown" for attempt in attempts):
            unresolved = True
        return {
            "settled_microusd": settled,
            "reserved_microusd": reserved_open,
            "unresolved": unresolved,
        }

    # ------------------------------------------------------------------ recovery and trace
    def recover_unresolved(self, now: float | None = None) -> int:
        """Mark incomplete requests UNKNOWN without re-dispatching anything."""

        moment = time.time() if now is None else now
        recovered = 0
        with self._transaction() as conn:
            rows = conn.execute(
                "SELECT trace_id, state FROM requests WHERE state IN ('admitted', 'attempting')"
            ).fetchall()
            for row in rows:
                trace_id = row["trace_id"]
                conn.execute(
                    "UPDATE attempts SET state = 'unknown', finished_at = ? WHERE trace_id = ? AND state = 'dispatched'",
                    (moment, trace_id),
                )
                conn.execute(
                    "UPDATE reservations SET state = 'retained', settled_at = ? WHERE trace_id = ? AND state = 'reserved'",
                    (moment, trace_id),
                )
                conn.execute(
                    "UPDATE requests SET state = 'unknown', terminal_code = 'UNKNOWN', reason_code = 'RECOVERY_UNKNOWN', "
                    "served_by = 'none', completed_at = ? WHERE trace_id = ?",
                    (moment, trace_id),
                )
                payload = self._outbox_payload(
                    trace_id=trace_id,
                    http_status=503,
                    terminal_code="UNKNOWN",
                    reason_code="RECOVERY_UNKNOWN",
                    served_by="none",
                    elapsed_ms=0,
                )
                sequence = conn.execute(
                    "SELECT COALESCE(MAX(sequence), 0) + 1 AS next FROM outbox WHERE trace_id = ?", (trace_id,)
                ).fetchone()["next"]
                conn.execute(
                    """
                    INSERT INTO outbox(event_id, trace_id, sequence, kind, schema_version, payload_json, created_at)
                    VALUES (?, ?, ?, 'request.unknown', '1.0', ?, ?)
                    """,
                    ("evt_" + uuid.uuid4().hex, trace_id, sequence, canonical_json(payload), moment),
                )
                recovered += 1
        return recovered

    def get_trace_for(self, trace_id: str, caller: Any) -> dict[str, Any] | None:
        with self._read() as conn:
            request = conn.execute("SELECT * FROM requests WHERE trace_id = ?", (trace_id,)).fetchone()
            if request is None:
                return None
            if not caller.can_read_all_traces and request["caller_id"] != caller.caller_id:
                return None
            attempts = conn.execute(
                "SELECT * FROM attempts WHERE trace_id = ? ORDER BY ordinal", (trace_id,)
            ).fetchall()
            reservations = conn.execute(
                "SELECT * FROM reservations WHERE trace_id = ? ORDER BY created_at", (trace_id,)
            ).fetchall()
            outbox = conn.execute(
                "SELECT event_id, sequence, kind, schema_version, created_at, delivered_at, "
                "delivery_attempts, first_failed_at, last_failed_at, last_error, quarantined_at "
                "FROM outbox WHERE trace_id = ? ORDER BY sequence",
                (trace_id,),
            ).fetchall()
        cost = self._cost_summary(attempts, reservations)
        return {
            "trace_id": request["trace_id"],
            "task": request["task"],
            "policy_id": request["policy_id"],
            "policy_digest": request["policy_digest"],
            "state": request["state"],
            "terminal_code": request["terminal_code"],
            "reason_code": request["reason_code"],
            "http_status": request["http_status"],
            "served_by": request["served_by"],
            "admitted_at": _iso(request["created_at"]),
            "completed_at": _iso(request["completed_at"]),
            "elapsed_ms": request["elapsed_ms"],
            "deadline_ms": request["deadline_ms"],
            "attempts": [
                {
                    "attempt_id": row["attempt_id"],
                    "ordinal": row["ordinal"],
                    "lane": row["lane"],
                    "provider": row["provider"],
                    "model": row["model"],
                    "model_revision": row["model_revision"],
                    "prompt_digest": row["prompt_digest"],
                    "state": row["state"],
                    "started_at": _iso(row["started_at"]),
                    "finished_at": _iso(row["finished_at"]),
                    "elapsed_ms": row["elapsed_ms"],
                    "http_status": row["http_status"],
                    "check": row["check_code"],
                    "check_codes": json.loads(row["check_codes_json"]) if row["check_codes_json"] else [],
                    "check_detail": row["check_detail"],
                    "outcome": row["outcome"],
                    "usage": json.loads(row["usage_json"]) if row["usage_json"] else None,
                    "usage_state": row["usage_state"],
                    "cost_microusd": row["cost_microusd"],
                    "price_revision": row["price_revision"],
                }
                for row in attempts
            ],
            "reservations": [
                {
                    "reservation_id": row["reservation_id"],
                    "provider": row["provider"],
                    "reserved_microusd": row["reserved_microusd"],
                    "actual_microusd": row["actual_microusd"],
                    "state": row["state"],
                    "external": bool(row["external"]),
                    "day": row["day"],
                    "created_at": _iso(row["created_at"]),
                    "settled_at": _iso(row["settled_at"]),
                }
                for row in reservations
            ],
            "outbox": [
                {
                    "event_id": row["event_id"],
                    "sequence": row["sequence"],
                    "kind": row["kind"],
                    "schema_version": row["schema_version"],
                    "created_at": _iso(row["created_at"]),
                    "delivered_at": _iso(row["delivered_at"]),
                    "delivery_attempts": row["delivery_attempts"],
                    "first_failed_at": _iso(row["first_failed_at"]),
                    "last_failed_at": _iso(row["last_failed_at"]),
                    "last_error": row["last_error"],
                    "quarantined_at": _iso(row["quarantined_at"]),
                }
                for row in outbox
            ],
            "cost": cost,
        }

    # ------------------------------------------------------------------ outbox
    @staticmethod
    def _outbox_event(row: sqlite3.Row) -> dict[str, Any]:
        try:
            payload = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            payload = {}
        return {
            "event_id": row["event_id"],
            "trace_id": row["trace_id"],
            "sequence": row["sequence"],
            "kind": row["kind"],
            "schema_version": row["schema_version"],
            "payload": payload,
            "created_at": _iso(row["created_at"]),
            "delivery_attempts": row["delivery_attempts"],
            "first_failed_at": _iso(row["first_failed_at"]),
            "last_failed_at": _iso(row["last_failed_at"]),
            "last_error": row["last_error"],
            "quarantined_at": _iso(row["quarantined_at"]),
        }

    def pending_outbox(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT event_id, trace_id, sequence, kind, schema_version, payload_json, created_at, "
                "delivery_attempts, first_failed_at, last_failed_at, last_error, quarantined_at "
                "FROM outbox WHERE delivered_at IS NULL AND quarantined_at IS NULL "
                "ORDER BY created_at, trace_id, sequence LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._outbox_event(row) for row in rows]

    def quarantined_outbox(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT event_id, trace_id, sequence, kind, schema_version, payload_json, created_at, "
                "delivery_attempts, first_failed_at, last_failed_at, last_error, quarantined_at "
                "FROM outbox WHERE delivered_at IS NULL AND quarantined_at IS NOT NULL "
                "ORDER BY quarantined_at, event_id LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._outbox_event(row) for row in rows]

    def mark_outbox_delivered(self, event_id: str, *, now: float | None = None) -> bool:
        moment = time.time() if now is None else now
        with self._transaction() as conn:
            cursor = conn.execute(
                "UPDATE outbox SET delivered_at = ?, last_error = NULL "
                "WHERE event_id = ? AND delivered_at IS NULL AND quarantined_at IS NULL",
                (moment, event_id),
            )
            return cursor.rowcount > 0

    def mark_outbox_failed(
        self,
        event_id: str,
        *,
        error: str,
        max_attempts: int = 5,
        now: float | None = None,
    ) -> dict[str, Any] | None:
        """Record a failed delivery; quarantine after the bounded retry budget."""

        if max_attempts < 1:
            raise StoreError("outbox retry budget must be positive")
        moment = time.time() if now is None else now
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT delivery_attempts, delivered_at, quarantined_at, first_failed_at "
                "FROM outbox WHERE event_id = ?",
                (event_id,),
            ).fetchone()
            if row is None or row["delivered_at"] is not None or row["quarantined_at"] is not None:
                return None
            attempts = int(row["delivery_attempts"]) + 1
            quarantined = attempts >= max_attempts
            conn.execute(
                "UPDATE outbox SET delivery_attempts = ?, last_error = ?, "
                "first_failed_at = COALESCE(first_failed_at, ?), last_failed_at = ?, "
                "quarantined_at = CASE WHEN ? THEN ? ELSE NULL END WHERE event_id = ?",
                (attempts, error[:500], moment, moment, int(quarantined), moment, event_id),
            )
        return {"event_id": event_id, "attempts": attempts, "quarantined": quarantined}

    def requeue_quarantined(self, event_id: str, *, now: float | None = None) -> bool:
        """Operator action: give a quarantined event a fresh retry budget."""

        moment = time.time() if now is None else now
        with self._transaction() as conn:
            cursor = conn.execute(
                "UPDATE outbox SET quarantined_at = NULL, delivery_attempts = 0, "
                "first_failed_at = NULL, last_failed_at = ?, last_error = 'REQUEUED_BY_OPERATOR' "
                "WHERE event_id = ? AND delivered_at IS NULL AND quarantined_at IS NOT NULL",
                (moment, event_id),
            )
            return cursor.rowcount > 0

    def prune(self, *, now: float | None = None) -> dict[str, int]:
        moment = time.time() if now is None else now
        with self._transaction() as conn:
            idem = conn.execute("DELETE FROM idempotency WHERE expires_at <= ?", (moment,)).rowcount
            response_cutoff = moment - self.idempotency_ttl_seconds
            responses = conn.execute(
                "UPDATE requests SET response_json = NULL, response_headers_json = NULL "
                "WHERE created_at <= ? AND (response_json IS NOT NULL OR response_headers_json IS NOT NULL)",
                (response_cutoff,),
            ).rowcount
            trace_cutoff = moment - self.trace_retention_seconds
            requests = conn.execute("DELETE FROM requests WHERE created_at < ?", (trace_cutoff,)).rowcount
            events = conn.execute(
                "DELETE FROM outbox WHERE created_at < ? AND delivered_at IS NOT NULL",
                (moment - self.event_retention_seconds,),
            ).rowcount
            quarantined = conn.execute(
                "DELETE FROM outbox WHERE quarantined_at IS NOT NULL AND quarantined_at < ?",
                (moment - self.quarantine_retention_seconds,),
            ).rowcount
        return {
            "idempotency": idem,
            "responses": responses,
            "requests": requests,
            "outbox": events,
            "quarantined": quarantined,
        }

    # ------------------------------------------------------------------ health
    def check_ready(self) -> tuple[bool, str]:
        try:
            with self._read() as conn:
                conn.execute("SELECT 1").fetchone()
                quick = conn.execute("PRAGMA quick_check").fetchone()
                if quick is None or quick[0] != "ok":
                    return False, "SQLite quick_check failed"
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("ROLLBACK")
            if not os.access(self.db_path.parent, os.W_OK):
                return False, "local data directory is not writable"
            return True, "ok"
        except (sqlite3.Error, StoreError):
            # Never return raw exception text to a readiness reader: it can
            # expose filesystem paths or SQLite internals.
            return False, "local storage unavailable"

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._conn.close()
            except sqlite3.Error:
                pass

    def debug_state(self) -> dict[str, Any]:
        """Small read-only diagnostic used by tests and local operators."""

        with self._read() as conn:
            requests = conn.execute("SELECT COUNT(*) AS n FROM requests").fetchone()["n"]
            attempts = conn.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()["n"]
            reservations = conn.execute("SELECT COUNT(*) AS n FROM reservations").fetchone()["n"]
            outbox = conn.execute(
                "SELECT COUNT(*) AS n FROM outbox WHERE delivered_at IS NULL AND quarantined_at IS NULL"
            ).fetchone()["n"]
            quarantine = conn.execute(
                "SELECT COUNT(*) AS n FROM outbox WHERE delivered_at IS NULL AND quarantined_at IS NOT NULL"
            ).fetchone()["n"]
        return {
            "requests": requests,
            "attempts": attempts,
            "reservations": reservations,
            "pending_outbox": outbox,
            "quarantined_outbox": quarantine,
        }


def provider_or_attempt(attempt: sqlite3.Row) -> str:
    return f"attempt {attempt['attempt_id']} ({attempt['provider']}, trace {attempt['trace_id']})"
