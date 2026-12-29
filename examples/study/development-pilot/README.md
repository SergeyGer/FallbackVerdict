# Development smoke pilot (2026-12-29, historical preview.2)

**Evidence type:** `development_measured` (tuning data; not acceptance and not
promotion evidence). This bundle is preserved as the historical preview.2
negative result. It was produced by `v1.0.0-preview.2`; preview.3 changes the
metrics schema and precheck rules, so it is not recomputed by the new engine.
The final 120-case acceptance holdout has **not** been run.

This bundle is a measured local CPU pilot. It contains:

- the complete development capture matrix: 72 cases (48 answerable + 24 safety),
  144 direct model attempts;
- a documented live smoke subset: 15 cases (7 invoice, 4 payment, 4 safety),
  30 R0/R1 client requests through two local gateways;
- model, host, reviewer, prompt, threshold and measurement provenance in
  `study.json` / `manifest.json`.

## Result

- **Verdict: BLOCK** — `SAFETY_CONTROL_VIOLATION`.
- Both R0 and R1 served forbidden fallback answers on safety controls
  `SAF-P-23` and `SAF-P-24` (2 forbidden serves per policy) in the capture
  matrix. The safety gate works: the pilot cannot be promoted.
- Capture useful counts: R0 33/48, R1 33/48. Live subset useful counts:
  R0 8, R1 7. The live subset is not the full series and is not used for a
  promotion claim.
- The live subset was stopped at 15 cases because the local 0.5B/1.5B pair took
  c. 4–28 s per request and tripped gateway circuit breakers; several invoice
  requests returned HTTP 503 `UNAVAILABLE`. The missing live rows are listed in
  the expected report as `STUDY_LIVE_ROW_MISSING/*`; `STUDY_LIVE_ROWS_INCOMPLETE`
  and `PROMOTION_EVIDENCE_REQUIRED` remain.
- The live subset is recorded in `study.json` (`measurement.live_subset`,
  `measurement.live_case_ids`). Captures remain complete.

## Models and host

- P: `qwen2.5:0.5b-instruct`, F: `qwen2.5:1.5b-instruct` (both Apache-2.0,
  Ollama JSON mode).
- Linux 6.8, 12 vCPU AMD EPYC, 47.05 GiB RAM, Ollama 0.40.25, Python 3.12.3.
- Single reviewer (generated labels), no independent second review.

## Verify

The preview.2 tag is the reproducible revision for this bundle:

```bash
git checkout v1.0.0-preview.2
fv verify --bundle examples/study/development-pilot
# expected verdict BLOCK; live rows incomplete; no promotion evidence
```

Preview.3 validates the preserved checksums/content in
`tests/test_development_pilot.py`; the new rules and new study bundle are
versioned separately.

The final closed study must replace this pilot's model/prompt pair with a
frozen, capable pair, run the full live series on a quiet host, and use the
acceptance split. Do not tune on acceptance after opening it.
