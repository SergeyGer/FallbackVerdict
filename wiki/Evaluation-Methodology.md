# Evaluation methodology

## Evidence sets in the specification

The full v1.0 protocol defines three non-overlapping sets, with the four teaching
cases kept outside all of them:

| Set | Size | Use |
| --- | ---: | --- |
| Development | 48 (24 per task) | Tune prompts, rules, timeouts and optional classifiers; keep exploratory runs |
| Acceptance | 120 (60 answerable per task, six strata of ten, 24 predeclared critical cases) | Required for a promotion claim |
| Safety controls | 24 (12 per task) | Required stop, refusal, unsupported input or conflict; excluded from extraction accuracy |

Preview.2 ships the **four authored teaching pairs**, a deterministic
development/acceptance corpus generator and a development smoke pilot. The
acceptance split is not opened and the final study is **NOT RUN**. A teaching
fixture can demonstrate a BLOCK but can never establish PASS; a development
pilot is tuning data and also cannot promote.

## Metrics

For answerable extraction cases, `N` counts every case once, including
timeouts, abstentions and invalid answers:

- **Useful answer rate:** `U / N`, where `U` is independently correct and within
  deadline.
- **Coverage:** served / N.
- **Wrong-served rate:** incorrect served / N.
- **Incorrect / served:** conditional error rate (undefined if nothing served).
- **Abstentions and late answers:** shown separately, not hidden in the useful
  denominator.
- **Gains and losses:** useful ↔ not-useful changes; `ΔU = gains − losses`.
  Newly wrong answers are counted separately, including abstention → wrong.
- **Gross rescues:** a wrong primary corrected by F.
- **Harmful replacements:** a correct primary replaced by a wrong F.
- **Preventable abstentions:** no answer served although a captured lane would
  have been useful and could have been attempted.
- **Cost per useful answer:** total foreground spend (including failed attempts)
  / U; undefined when U = 0. Shadow, judge and collection spend are separate.
- **Operating load:** fallback calls / N, reasons, p50 and p95 with counts, CPU
  seconds per useful answer for a live study.
- **Percentiles:** nearest rank with the sample size shown.

The report includes per-policy aggregates, per-task counts, latency summaries,
fallback reason counts, cost, rescue/harm metrics and per-case traces. The
Studio shows cost vs useful rate with a table alternative.

### Four-case fixture results

| Measure | R0 | R1 |
| --- | ---: | ---: |
| Useful | 2 / 4 | 2 / 4 |
| Wrong served | 1 | 1 |
| Abstain | 1 | 1 |
| Cost (simulated µ$) | 1,200 | 2,000 |
| Cost per useful | 600 | 1,000 |
| Fallback calls | 2 | 4 |
| Gross rescues | 1 | 2 |
| Harmful replacements | 0 | 1 |
| Preventable abstentions | 0 | 0 |
| Latency p50 / p95 (fixture ms) | 45 / 111 | 111 / 111 |
| Gains / losses | — | C021 / C014 |

The equal 2/4 totals hide a critical regression and a 66.7% increase in cost per
useful answer. R1's extra fallback call rescued C021 and replaced the correct
C014 with a runtime-valid but semantically wrong answer.

## Verdict and precedence

`verdict` is one of `PASS`, `BLOCK`, `INCONCLUSIVE`:

1. **BLOCK** on any established violation, even if some evidence is missing or
   the run is a small fixture.
2. **INCONCLUSIVE** when no violation is established but a required comparison is
   missing, incompatible, undefined, or promotion evidence is absent.
3. **PASS** only when every gate clears on a complete acceptance run.

Reasons are machine-readable. `reasons` holds established violations;
`incomplete_reasons` holds missing evidence. The candidate is never promoted
automatically; the release owner must approve a specific passing digest.

### Implemented gates

The fixture and measured evidence share the violation rules:

- any wrong answer on a critical label → `CRITICAL_WRONG/<case>`
- safety-control violation → `SAFETY_CONTROL_VIOLATION`
- absence of measured study evidence → `PROMOTION_EVIDENCE_REQUIRED`
- capture cost increase remains a fixture diagnostic; promotion efficiency uses
  measured CPU, not simulated fixture cost

A promotion requires a measured study with a complete **capture matrix** and
complete **live series**. The capture and live series both feed correctness and
safety; the live series alone feeds latency, CPU efficiency and benefit:

- **Completeness:** 120 answerable, 60 per task, 24 safety, six strata of ten and
  two critical cases per stratum. Development is 48/24, safety 12 per task.
- **Critical correctness:** zero wrong critical acceptance cases in either series.
- **Safety:** zero forbidden dispatches/served content; all safety controls take
  the required action in either series.
- **Correctness:** at least 54 useful per task in a complete capture; no decrease
  in useful count and no increase in wrong-served count per task versus R0.
- **Latency:** no success after deadline; observed live p95 ≤ 30,000 ms and
  ≤ 110% of R0 p95.
- **Efficiency:** live CPU per useful answer ≤ 110% of R0.
- **Benefit:** at least +1 useful answer overall, or at least 5% lower live CPU
  per useful answer; otherwise keep the incumbent.
- **Boundaries:** 30,000 ms passes, 30,001 fails; 110% passes, one unit over
  fails; 54/60 passes; +1 useful and exactly 5% CPU reduction pass.
- **Missing vs zero:** a missing cell never erases a proven critical/safety
  violation — the result is BLOCK with the omission list. If only omissions
  remain, the result is INCONCLUSIVE. Full-sample numerical floors apply only to
  complete samples. Zero measured CPU is incomplete, not free.
- **Invalid vs incomplete:** duplicate request ID, unknown case, digest/model/
  threshold/family mismatch or malformed study JSON is an invalid package (exit
  code 3). Absent measurements/metadata are incomplete.

These are engineering tolerances, not statistical guarantees. A full study must
still publish paired gain/loss counts, per-task denominators and a 95% paired
bootstrap interval for `ΔU/N`. Synthetic PASS controls are test scaffolding and
are never measured evidence.

### Measured study schema

`study.json` is referenced by `manifest.study_file`. It contains the host,
models and licences, reviewer metadata, measurement method, thresholds, the
capture series and the live series; each live row carries request/case/policy
IDs, HTTP/terminal status, final answer, served-by, fallback flag, elapsed and
CPU milliseconds, and frozen input/label digests. See
[Evidence bundle and CLI](Evidence-Bundle-and-CLI) and
[CPU study methodology](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/cpu-study-methodology.md).

### Paired bootstrap

`bootstrap_family_delta` resamples template families with replacement 10,000
times using fixed seed `20261228`, preserving pairing, and reports the 95%
interval and number of families. It is computed only when a bundle requests
promotion evidence; the four-case fixture does not have family labels or enough
families for a directional claim. The implementation is unit-tested.

## Minimum comparisons (full study protocol)

The specification requires scoring P alone, F alone, fallback on transport
errors only, fallback on transport or schema failures, R0 and R1, plus a
rules-only extractor. All serving policies retain non-bypassable safety, citation
and task checks. Only R0 and R1 are compared in the preview fixture; the wider
matrix is **NOT RUN**.

A hindsight best-of-two is an upper bound only, never a serving policy. If a
rules-only extractor wins, it should be recommended for that task.

## Capture and freeze protocol (when run)

1. Review labels before inference; record reviewer count and adjudication;
   identify single-reviewer data. The corpus generator records the label
   revision; preview.2 used one reviewer.
2. Freeze prompts, model digests, decoding parameters (including Ollama JSON
   mode), schemas, price card, hardware, policy and thresholds before opening
   the holdout.
3. Run two distinct pinned local models on all acceptance inputs, independently,
   alternating order per case; record every timeout/refusal. Never replace a
   failed attempt with a better rerun.
4. Run the live series on two local gateways (R0 active and R1 active), alternating
   R0/R1 per case, with a warm-up. Measure client elapsed and process CPU for the
   selected gateway plus `ollama serve` and its helper processes. The live series
   is the latency/CPU/benefit evidence; the capture replay is a second
   correctness/safety dataset and an estimate.
5. Report model licences, host details and limitations. A repeatable replay does
   not imply new model calls are deterministic.

Preview.2 provides the generator, runner, schema, gates and drift checks. The
development smoke pilot is published; the acceptance captures and full live
series are **NOT RUN**. See
[Release evidence and status](Release-Evidence-and-Status).

## Baseline comparison in the Studio

The precomputed scenarios are one-setting changes evaluated by the same CLI
engine:

| Scenario | Useful | Cost µ$ | Candidate gains / losses vs R1 | Verdict |
| --- | ---: | ---: | --- | --- |
| R1 as proposed | 2 / 4 | 2,000 | — | BLOCK |
| Trigger disabled | 2 / 4 | 1,200 | C014 / C021 | INCONCLUSIVE |
| Attempt limit 1 | 1 / 4 | 400 | C014 / I017, C021 | INCONCLUSIVE |
| Deadline 1,100 ms | 1 / 4 | 400 | C014 / I017, C021 | INCONCLUSIVE |

None reaches PASS because the teaching fixture is not promotion evidence. The
scenarios show why a single aggregate cannot answer the release question.
