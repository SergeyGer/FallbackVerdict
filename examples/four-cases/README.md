# Four-case authored evidence bundle

This directory is a frozen, synthetic teaching bundle for specification v1.0
sections 01 and 09. It is **not** a measured holdout and cannot authorize a
release promotion.

## Provenance

- Four authored pairs: I017, C014, C021 and I044.
- All provider statuses are HTTP 200. Both policies finish on time.
- Prices are simulated microdollars: P = 100, F = 400 per dispatched attempt.
- Service times (40/65 ms), gateway overhead (4 ms) and validation time (1 ms)
  are fixture inputs used by the offline clock.
- Labels are independent of captures and are kept in `labels.json`.
- No real model, customer data or provider credential was used.

## Expected decision

`R1` is **BLOCK** for:

- `CRITICAL_WRONG/C014` — the fallback replaces the correct 30-day payment
  window with the 60-day termination notice on L2 even though the citation
  passes the runtime duration check.
- `COST_INCREASE_OVER_10_PERCENT` — cost per useful answer rises from 600 to
  1,000 simulated µ$.

`R0` and `R1` both have 2/4 useful answers; `C021` is a gain and `C014` is a
loss. `I017` is a rescue in both; `I044` is rejected in both. The control with
the soft trigger disabled restores C014 and loses C021, giving INCONCLUSIVE
because the teaching set has no promotion evidence.

## Integrity

`checksums.sha256` covers the six JSON payload files. `expected_report.json`
is deterministically recomputed from sources, captures, labels, policies and
timing inputs. `fv verify` checks both. Do not edit payload files by hand; use
`scripts/build_four_cases.py` for a reviewed refresh.

## Reproduce

```bash
fv replay --bundle examples/four-cases --base R0 --candidate R1    # exit 1: expected BLOCK
fv verify --bundle examples/four-cases                            # exit 0: faithful reproduction
fv explain --bundle examples/four-cases --case C014
fv export-test --bundle examples/four-cases --case C014 --out regressions
```

Evidence type: **authored_fixture**. Every public presentation of these cases
must display that fact and the simulated cost/timing basis.
