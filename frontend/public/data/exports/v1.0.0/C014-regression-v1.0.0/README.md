# Regression fixture C014

- **Evidence type:** `authored_fixture` — Authored teaching fixtures · all attempts on time · simulated microdollars
- **Source:** `payment_days_v1` with 2 numbered lines
- **Baseline policy:** `R0` (snapshot digest `91ac0b82a8343dc461c11f71613e63bc558bd11af57512aaabbfeadf658a917b`)
- **Candidate policy:** `R1` (snapshot digest `5ef00fa15138f886db0c6376172a21e79a5aa9d7406cf1ff182e35a40f6ad2e6`)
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
