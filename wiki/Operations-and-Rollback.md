# Operations and rollback

## Configuration

Environment variables use the `FV_` prefix. A `.env` file is read from the
working directory (or Compose `env_file`). `.env` is ignored by git.

| Variable | Default | Meaning |
| --- | --- | --- |
| `FV_CONFIG_FILE` | `config/routes.yaml` | Routing configuration path |
| `FV_DATA_DIR` | `var` | Local data directory (SQLite) |
| `FV_HOST` | `127.0.0.1` | Gateway bind host |
| `FV_PORT` | `8080` | Gateway bind port |
| `FV_ACTIVE_POLICY` | unset | Optional override of `active_policy` from config |
| `FV_API_TOKEN` | unset | Convenience owner token (16+ chars) |
| `FV_OPERATOR_TOKEN` | unset | Convenience operator token; can read all traces |
| `FV_API_TOKENS` | unset | JSON list of `{id, role, token, tasks?}` entries |
| `FV_WORKER_ENABLED` | `false` | Run the outbox worker inside `fv serve` |
| `FV_OUTBOX_POLL_MS` | `1000` | Worker poll interval |
| `FV_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Used by `routes.ollama.yaml` |
| `FV_PRIMARY_MODEL` / `FV_FALLBACK_MODEL` | tags in config | Local Ollama tags |
| `FV_PRIMARY_MODEL_REVISION` / `FV_FALLBACK_MODEL_REVISION` | tags | Pinned revision labels recorded in traces |

`FV_API_TOKEN` and `FV_OPERATOR_TOKEN` are conveniences; for multiple owners,
scoped tasks or custom IDs use `FV_API_TOKENS`. At least one token is required
for `fv serve`; startup fails closed otherwise. `fv worker` does not require a
token.

## Run locally

```bash
cp .env.example .env
# edit both placeholder tokens
.venv/bin/fv serve
# in another terminal
.venv/bin/fv worker
```

- Gateway: `http://127.0.0.1:8080` (loopback by default).
- Readiness: `GET /health/ready` requires a valid loaded policy, writable local
  storage and configured required adapters. It does not call a model.
- The worker can be omitted for replay-only use; outbox events remain pending.
- `FV_WORKER_ENABLED=true` runs the worker inside the gateway process; in
  Compose use the separate `worker` service instead.

## Docker Compose

```bash
cp .env.example .env
# set FV_API_TOKEN and FV_OPERATOR_TOKEN
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:8080/health/ready
docker compose down
```

Services: `gateway` (fixture profile by default), `worker`, and an optional
`ollama` behind the `local-models` profile. Published ports bind to loopback.
State is in the `gateway-data` volume (`/app/var`).

### No automatic start after reboot

- Every service, including `ollama`, uses `restart: "no"`.
- After a Docker daemon restart or server reboot, containers do not come back.
- The optional `deploy/systemd/fallback-verdict.service` intentionally has no
  `[Install]` section. `systemctl enable` cannot wire it into a boot target.
  Start it on demand with `systemctl start fallback-verdict.service`; stop it
  with `systemctl stop fallback-verdict.service`.
- Compose and systemd are the only supported service paths; nothing is
  installed into an auto-start target by this repository.

A server reboot is expected to leave FallbackVerdict **down** until an operator
starts it. That is the intended safety property.

### Optional Ollama profile

```bash
# 1. Start only the ollama service with its profile
docker compose --profile local-models up -d ollama

# 2. Pull the two local models (large download; licences apply)
docker compose exec ollama ollama pull qwen2.5:3b-instruct
docker compose exec ollama ollama pull llama3.2:3b-instruct

# 3. Point the app at the local-model profile
#    Add to .env:
#      FV_CONFIG_FILE=/app/config/routes.ollama.yaml
#      OLLAMA_BASE_URL=http://ollama:11434
docker compose up -d --force-recreate gateway worker
```

The `local-models` profile is not started by default. The real model study is
**NOT RUN** in this preview; adapters are mock-tested only. Model tags are not
digests; record upstream revisions before a real capture.

## Baseline ownership and rollback

- Baseline: **R0**, owned by the release owner **Sergey Gerasimov
  (`@SergeyGer`)**.
- Baseline snapshot digest:
  `9638d1a31eb26f0253b3176c19fb0f6c824abab7ddd876e0553ba8c61b2a07b9`.
- Known failing candidate: **R1**, digest
  `39053d3a33b2c0378fde144423d5589e8d2a187b5f32ec11604d1ef05b9400ef`.

R0/R1 are pinned in the bundle. The active target is `active_policy` in
`config/routes.yaml` (or `FV_ACTIVE_POLICY`). R1 is blocked by
`CRITICAL_WRONG/C014` and `COST_INCREASE_OVER_10_PERCENT`.

### Demonstrate rollback from the known failing candidate

```bash
fv replay --bundle examples/four-cases --base R0 --candidate R1
# exit 1: BLOCK; C014 critical wrong; R1 cost 2,000 vs R0 1,200
```

If an operator had promoted R1, rollback means restoring R0, not deleting the
evidence:

1. Set `active_policy: R0` (remove `FV_ACTIVE_POLICY` if set).
2. Reload the gateway: `SIGHUP` for policy-only change, or restart/recreate
   containers for provider changes.
3. Confirm R0 serves C014 as useful and the candidate remains blocked with
   `fv replay`.
4. Restore the last passing baseline digest if config/evidence drifted:

   ```bash
   fv verify --bundle examples/four-cases
   fv replay --bundle examples/four-cases
   ```

5. C021 will be lost when the trigger is disabled. Record that trade-off; do not
   silently edit labels or expected reports.

The full procedure, including restoring files from a last-passing revision and
handling the trade-off, is in the
[rollback runbook](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/rollback-runbook.md).

## Key revocation

- **Gateway token:** generate a new value (`openssl rand -hex 32`), update `.env`
  or environment, restart/recreate the gateway. Old tokens stop working
  immediately. No raw token is stored in SQLite; only caller hashes remain in
  historical traces.
- **Operator token:** rotate separately. It can read all traces but cannot infer.
- **Provider key:** revoke at the provider first, then update the env variable
  named by `api_key_env` (for example `OPENROUTER_API_KEY`), then recreate the
  gateway. Never put keys in YAML, commits, traces or reports.
- **Exposed token:** revoke at the issuer. Rewriting git history is not
  sufficient. Secret scanning/push protection help prevent future commits.

## Retention, backup and restore

Defaults in `config/routes.yaml`:

- idempotency binding: 24 hours
- cached response body/headers: 24 hours
- trace history: 7 days
- delivered outbox events: 7 days; quarantined events: 30 days
- pending outbox events: survive request deletion and prune until delivered or
  quarantined
- local SQLite file mode: 0600; parent directory mode 0700

Cleanup runs on gateway startup and on a periodic task independent of the outbox
worker; the worker and `fv worker --once` also prune. `requests` older than the
trace retention window are deleted with their attempts/reservations, but outbox
events are not cascaded: a pending event remains until delivered or quarantined.

The worker attempts at most five deliveries; a failing event is quarantined and
is no longer retried automatically. Inspect and requeue it by ID (the `event_id`
is preserved and no model is recalled):

```bash
fv outbox
fv outbox --json
fv outbox --requeue <EVENT_ID>
```

A requeue resets the bounded retry budget. The HTTP trace exposes counts through
readiness/diagnostics; it does not expose event payloads.

Backup while the gateway is stopped or using SQLite's online backup:

```bash
sqlite3 var/fallback-verdict.sqlite3 ".backup 'var/backup.sqlite3'"
```

Restore by replacing the file while the gateway is stopped, then restart. The
public bundle is immutable evidence; do not edit it in place without a reviewed
refresh.

## UNKNOWN attempts and recovery

After a crash between dispatch and commit, startup recovery marks the request and
dispatched attempts `UNKNOWN`, retains reservations and emits
`request.unknown`. A duplicate of the original idempotency key returns
`409 IN_PROGRESS`; it does not reissue the call. The worker never repeats model
calls. An operator must:

1. read the trace (`GET /v1/traces/{id}` with the owner/operator token);
2. reconcile provider billing/usage outside the gateway;
3. use a new idempotency key only after confirming no unresolved charge.

There is no automatic "resolve unknown" command in the preview. This fail-closed
behavior is intentional; see
[ADR 0003](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0003-sqlite-outbox-and-unknown-attempts.md).

## Health, troubleshooting and alerts

| Symptom | Likely cause / action |
| --- | --- |
| `401 UNAUTHENTICATED` | Missing/invalid bearer token; check `.env` and restart |
| `403 POLICY_DENIED` | Token task scope, operator attempting inference, or remote path without an exact synthetic catalogue match |
| `409 IN_PROGRESS` | Duplicate key on an unfinished/UNKNOWN request; reconcile or use a new key after resolution |
| `422 ABSTAIN` | Input precheck/declared abstention/insufficient time; inspect trace and send for review |
| `/health/ready` 503 | Invalid/stale policy, unwritable storage, or missing required adapter/credential; check `checks` |
| `429 LIMIT_REACHED` | Queue full, budget exhausted, or provider rate limit; respect `Retry-After` |
| `503 UNAVAILABLE` | Validator outage, persistence loss, unavailable adapter, or failed terminal commit; inspect logs/trace; pending intent may be UNKNOWN |
| `504 DEADLINE_EXCEEDED` | Monotonic deadline spent; do not use late content |
| Worker not delivering | Subscriber failed or DB unavailable; pending events remain; restart worker; local replay still works |
| Quarantined outbox event | Five failed delivery attempts; fix the subscriber, then `fv outbox --requeue <EVENT_ID>`; same event ID, no model recall |
| Response body missing after 24 h | Intentional scrub; trace metadata remains for 7 days |

No read endpoint triggers inference. Health checks should not be used as a
provider probe. Monitor pending outbox count and UNKNOWN traces local to the host;
there is no external telemetry exporter in this preview.

## Related

- [Release evidence and status](Release-Evidence-and-Status)
- [Security, privacy and threat model](Security-Privacy-and-Threat-Model)
- [CI, Code Scanning and Rulesets](CI-Code-Scanning-and-Rulesets)
