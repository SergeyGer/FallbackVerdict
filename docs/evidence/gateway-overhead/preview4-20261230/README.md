# Gateway overhead — section 13, preview.4

**Code:** `0c8a5d1` (clean). **Run:** `preview4-gateway-overhead-20261230`.
**Host:** `vmd217536`, AMD EPYC (with IBPB), 12 logical CPUs; benchmark scope
limited by `systemd-run` to `CPUQuota=400%`, `MemoryMax=8G`, `MemorySwapMax=0`
(observed `cpu.max 400000 100000`, `memory.max 8589934592`, `memory.swap.max 0`).
**Fixture:** one 2048-byte `invoice_due_v1` source; authoritative answer
`{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}`; fixture adapter
model time 0. **Load:** 100 warm-ups + 1000 timed POSTs per mode at concurrency
8; unique idempotency keys; persistent httpx client; no trace GETs in the timed
window.

The gateway is `scripts/overhead_server.py` (a test-only entrypoint that wraps
the real `check_output`); validation is measured directly with 1000 timed calls
of `check_output` on the same fixture/source/answer, in addition to the
gateway's own validation inside the gateway p95. No model is called; no API
schema or trace field was changed.

| Mode | Worker | Validation p50/p95/p99 | Gateway p50/p95/p99 | Errors | Outbox |
| --- | --- | --- | --- | ---: | --- |
| online | worker enabled (in-gateway) | 0.011 / 0.029 / 0.085 ms | 39.172 / 75.052 / 114.203 ms | 0/1000 | 1100 delivered, 0 pending |
| offline | worker disabled | 0.011 / 0.029 / 0.065 ms | 35.599 / 80.937 / 115.520 ms | 0/1000 | 0 delivered, 1100 pending |

Gates: validation p95 ≤ 50 ms and gateway p95 ≤ 100 ms both pass; errors 0;
warm-up errors 0. The worker-online run delivered all 1100 events; the
offline run left all 1100 pending and the foreground path stayed healthy.
Per-request samples are in `raw-samples-{online,offline}.jsonl` (timed and
warm-up rows; `model_ms: 0`), validation samples in
`validation-samples-{online,offline}.jsonl`; `environment.json` records the
limits, commit, `Cpus_allowed_list`, config/fixture hashes and versions.
`summary.json` contains the nearest-rank percentiles and gates. The server
logs are empty (no warnings/errors).
