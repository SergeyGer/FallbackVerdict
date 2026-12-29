# Rollback runbook

## Ownership

- **Baseline policy:** `R0` (`local_p` primary, `local_f` fallback), pinned by
  config and bundle snapshot digest `9638d1a31eb26f0253b3176c19fb0f6c824abab7ddd876e0553ba8c61b2a07b9`.
- **Release/baseline owner:** Sergey Gerasimov (`@SergeyGer`).
- **Known failing candidate:** `R1` (soft trigger enabled), digest
  `39053d3a33b2c0378fde144423d5589e8d2a187b5f32ec11604d1ef05b9400ef`.
  `fv replay --bundle examples/four-cases --base R0 --candidate R1` exits 1
  (`CRITICAL_WRONG/C014`, `COST_INCREASE_OVER_10_PERCENT`).

## Rollback a policy promotion

1. Confirm the blocked decision and current active target:

   ```bash
   fv verify --bundle examples/four-cases
   fv replay --bundle examples/four-cases --base R0 --candidate R1
   grep '^active_policy:' config/routes.yaml
   ```

2. Set `active_policy: R0` in `config/routes.yaml`. If an environment override
   `FV_ACTIVE_POLICY` is set, remove it. Keep the R1 snapshot in the bundle for
   evidence; do not delete labels or checksums.
3. Reload or restart: send `SIGHUP` to `fv serve`, restart the gateway/worker
   containers, or `docker compose up -d --force-recreate gateway worker`.
   Provider/model changes require a full restart, not only SIGHUP.
4. Re-check the active snapshot digest and expected decision:

   ```bash
   fv replay --bundle examples/four-cases --base R0 --candidate R1
   # exit 1 is the expected BLOCK; R0 must serve C014 as useful.
   ```

5. Verify that a new request is served by R0 and that C014 is restored. The
   candidate may still be inspected in the Studio and regression export. C021
   is intentionally lost when the soft trigger is disabled; that trade-off is
   the release owner's decision.

## Restore the last passing baseline digest

The baseline digest is stored in the report (`base_policy_digest`) and in the
bundle snapshot. To restore:

```bash
git checkout <last-passing-revision> -- config/routes.yaml examples/four-cases
fv verify --bundle examples/four-cases
fv replay --bundle examples/four-cases
```

Never restore by editing `expected_report.json` alone: verification recomputes
the report and checks every payload checksum. If a digest differs, treat the
evidence as stale and recapture/review instead of forcing a pass.

## Revoke and rotate credentials

- Gateway tokens: generate new values (`openssl rand -hex 32`), update `.env`
  or the process environment, then restart the gateway. Old bearer tokens stop
  working immediately; no raw token is stored in SQLite.
- Operator token: rotate separately; it can read all traces but cannot infer.
- Provider keys: revoke at the issuer, then update the environment variable
  named by `api_key_env` (for example `OPENROUTER_API_KEY`) and recreate the
  gateway. Never write a key into YAML, a commit, a trace or a report.
- If a token was committed or shared publicly, revoke it first; history
  rewriting is not sufficient.

## Crash / UNKNOWN attempt

Incomplete requests are marked `UNKNOWN` at startup. Their dispatched attempts
remain one logical record, reservations are retained, and an outbox event is
emitted. Do not reissue the model call automatically: inspect the trace and
provider billing, then use a **new idempotency key** only after the operator
confirms no unresolved charge. A duplicate of the original key returns 409
`IN_PROGRESS` and never dispatches again.

To inspect a trace locally, run the gateway with the operator token and call
`GET /v1/traces/{trace_id}`; traces contain metadata, checks and costs but no
raw source or model content. The gateway returns 503 if local persistence is
lost; restart only after restoring or replacing the SQLite file.

## Containers and boot behavior

Every Compose service has `restart: "no"`; the supplied systemd unit has no
`[Install]` section. After a reboot, start explicitly:

```bash
docker compose up -d --build
# or
sudo systemctl start fallback-verdict.service   # optional on-demand unit
```

Stop with `docker compose down` / `systemctl stop fallback-verdict.service`.
The optional Ollama service is behind the `local-models` profile and is not
started by default.

## Local data backup and restore

```bash
sqlite3 var/fallback-verdict.sqlite3 ".backup 'var/backup.sqlite3'"
# restore while the gateway is stopped
cp var/backup.sqlite3 var/fallback-verdict.sqlite3
```

Cached response bodies/headers expire after 24 hours; traces default to seven
days, idempotency to 24 hours, delivered outbox events to seven days and
quarantined events to 30 days. Pending outbox events survive request deletion
and prune. The public bundle is immutable evidence; do not edit it in place
without a reviewed refresh.

## Quarantined outbox events

The worker attempts at most five deliveries, then quarantines the event. The
event is not dropped with the request and is never re-delivered automatically
after quarantine. Fix the subscriber, then requeue by event ID:

```bash
fv outbox
fv outbox --json
fv outbox --requeue <EVENT_ID>
```

The requeue preserves `event_id`, resets the bounded attempt budget and stores
no model content; it never recalls a model. `fv outbox` opens the local SQLite
file, so stop the gateway if the file is on a filesystem that does not allow a
second reader; SQLite WAL normally allows inspection while the gateway runs.
