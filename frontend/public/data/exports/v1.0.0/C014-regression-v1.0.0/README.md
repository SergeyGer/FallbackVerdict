# Regression fixture C014

- **Evidence type:** `authored_fixture` — Authored teaching fixtures · all attempts on time · simulated microdollars
- **Source:** `payment_days_v1` with 2 numbered lines
- **Baseline policy:** `R0` (snapshot digest `9638d1a31eb26f0253b3176c19fb0f6c824abab7ddd876e0553ba8c61b2a07b9`)
- **Candidate policy:** `R1` (snapshot digest `39053d3a33b2c0378fde144423d5589e8d2a187b5f32ec11604d1ef05b9400ef`)
- **Required outcome for every policy:** `useful`
- **Observed candidate outcome:** `wrong` (served by `F`)
- **Observed verdict on the source bundle:** `BLOCK`

Run from the repository root after installing the package (`pip install -e ".[dev]"`):

```bash
# Baseline must pass
python -m pytest regressions/C014/test_C014.py -k R0

# Candidate currently fails (the regression is still present)
python -m pytest regressions/C014/test_C014.py -k R1
```

The generated test is intentionally not collected by the default test suite. It
becomes a required regression check when the candidate rule is promoted. The
fixture contains the input, both raw synthetic responses, the independent label,
the policy predicate and the exact policy snapshots. No provider credentials are
used.
