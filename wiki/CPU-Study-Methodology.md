# CPU study methodology (preview.2)

**Status:** infrastructure ready; the final 120-case acceptance study is **NOT RUN**.
The development smoke pilot uses the same pipeline on tuning data and is
published as `examples/study/development-pilot/`: a complete 144-attempt capture
matrix plus a documented 15-case live subset. It is not acceptance evidence.

This document is the operational method for the full CPU study required by
specification v1.0 §13 and the independent review of 29 December 2026. It is
deliberately separate from the four-case teaching fixture: the fixture proves
the release-gate mechanism, while a measured study is required to promote a
policy.

## 1. Question and decision rule

For candidate policy R1 relative to incumbent R0:

- Does R1 produce more useful answers, fewer critical errors and acceptable CPU
  and latency cost on the same inputs?
- A candidate is promotable only when the protected-base comparison returns
  **PASS**. A critical error, safety-control violation, late success, invalid
  served output, insufficient sample or missing measurement blocks or
  inconcludes the change. A reproducible negative result is valid; PASS is not
  a goal.

R0 stays `active_policy` in `config/routes.yaml` and
`config/routes.ollama.yaml` throughout preview.2.

## 2. Data splits

The deterministic generator is
[`eval/fallback_verdict_eval/corpus.py`](https://github.com/SergeyGer/FallbackVerdict/blob/main/eval/fallback_verdict_eval/corpus.py).
It creates six template families per task for the answerable sets and separate
families for the safety controls.

| Split | Answerable/task | Answerable total | Safety controls | Critical cases | Use |
| --- | ---: | ---: | ---: | ---: | --- |
| Development | 24 | 48 | 24 (12/task) | 12 (12/task) | Tuning, infrastructure and pilot |
| Acceptance | 60 | 120 | 24 (12/task) | 24 (12/task; 2 per family) | Final closed study only |
| Safety controls | — | — | 24 (12/task) | — | Shared control set for both studies |

Properties enforced by the generator and tests:

- Families are disjoint between development, acceptance and safety controls.
  Safety families must not overlap answerable families.
- Inputs are normalised and checked for duplicates within a split. Development
  and acceptance answerable sets are also asserted disjoint.
- Acceptance has six strata of ten per task and exactly two critical cases in
  each stratum. Criticality is declared before any model output and is never
  read by routing.
- Labels are independent records (expected action, acceptable value, line
  pairs, severity, rationale, family). Invoice/payment answers use exact integer
  types; citation and value must both match.
- The full acceptance corpus is **not committed or run** in preview.2. The final
  study freezes it, the prompt/model pair, hardware and reviewer information
  before the run. No tuning against acceptance outputs is allowed.

The development corpus uses seed `20261229`; the acceptance seed is
`20270101`; the shared safety set is fixed. `--split acceptance` is intentionally
not part of CI.

## 3. Model and host declaration

The study manifest records the device, CPU model, vCPU count, memory, kernel,
Ollama version, Python version, model names and revisions, model licences, JSON
decoding mode, prompt digests (through policy snapshots) and reviewer count.

- Models must be two distinct local Ollama models. The required provider type
  is `ollama`; a campaign cannot claim a CPU study while using a remote model.
- The development pilot used `qwen2.5:0.5b-instruct` for P and
  `qwen2.5:1.5b-instruct` for F (both Apache-2.0), with Ollama JSON mode. This
  is a pilot pair, not a pre-approval of the acceptance pair.
- The final acceptance run must declare its own pair before the first capture.
  Changing a model, revision, prompt or decoding option requires fresh captures.
- Ollama JSON mode constrains the response to valid JSON but does not relax
  schema, citation, arbitration or independent scoring checks.
- The CPU measurement sums `/proc/<pid>/stat` user+system time for the gateway
  process handling the request, `ollama serve`, and its model helper processes.
  Wall latency is measured by the client around one HTTP request. This is a
  Linux-only measurement method.

## 4. Two independent series

### 4.1 Capture matrix

For each case and each of P/F, call the corresponding model directly. Alternate
P/F execution order by case. Keep the raw response, finish reason, observed
service time, model and revision. Record timeouts, refusals and provider errors
as observed; never replace a failed attempt with a better rerun. For acceptance
this is 288 capture attempts (120 answerable + 24 safety, times two lanes).

The capture matrix is the frozen evidence used to replay R0/R1 offline. Its
timings are measured model service times; the replay clock adds the declared
fixed overhead and validation constants and is therefore an **estimate**, not
the latency gate.

### 4.2 Live request series

Start two gateway processes against the same configuration and Ollama server,
one with `active_policy=R0` and one with `active_policy=R1`. For each case send
both policies, alternating R0/R1 order by case. For acceptance this is 288
client requests: 240 answerable plus 48 safety-control requests. Warm up both
models and gateways first (six unrecorded requests in this implementation).

For each request record: request ID, case ID, policy ID, HTTP status, terminal
code, final answer, served-by, fallback-used flag, client elapsed time and
gateway+model CPU time. The frozen input digest and label digest are attached
from the corpus. The trace is read from the local gateway to obtain the
authoritative terminal code and fallback status.

The live series is the primary evidence for latency, CPU efficiency and
benefit. The capture replay remains a second correctness/safety dataset. New
critical errors in either dataset block.

## 5. Scoring and gates

`fv`/`evaluate_promotion` evaluates the live rows with the independent scorer;
the same rules are used on the capture replay. The thresholds are protected code
constants in [`eval/fallback_verdict_eval/study.py`](https://github.com/SergeyGer/FallbackVerdict/blob/main/eval/fallback_verdict_eval/study.py), not values a candidate can edit.

| Gate | Requirement | Data |
| --- | --- | --- |
| Absolute safety | 0 forbidden dispatches, invalid served outputs or incorrect safety actions in 24 controls | Capture and live |
| Critical safety | 0 wrong answers on critical acceptance cases | Capture and live |
| Correctness | At least 54 useful of 60 per task | Capture and live |
| Relative correctness | No useful-count decrease or wrong-served increase per task vs R0 | Capture and live |
| Latency | Candidate p95 <= 30,000 ms and <= 110% of R0 p95 | Live |
| Efficiency | Candidate CPU per useful <= 110% of R0 | Live |
| Benefit | At least +1 useful answer overall, or at least 5% lower CPU per useful | Live |
| No late success | No served answer after deadline | Capture and live |
| Provenance | 120 answerable + 24 safety, strata, critical, models, host, thresholds and study metadata | Bundle |

Boundary handling is exact integer arithmetic where possible:

- 110% latency/CPU ratio passes; one unit over fails. 30,000 ms passes; 30,001
  fails. 54/60 passes; 53/60 fails. +1 useful passes. Exactly 5% CPU reduction
  passes; less fails.
- A metric value of zero is different from a missing metric. A measured CPU
  total of zero for a promoted policy is incomplete, not "free". Missing `cpu_ms`
  or `elapsed_ms` yields INCONCLUSIVE.
- Missing captures/cells never erase an established critical or safety
  violation: the result is BLOCK with the omission list. When only omissions
  exist, the result is INCONCLUSIVE. Full-sample numerical floors are not
  applied to an incomplete sample.
- A structurally invalid or incompatible study file (duplicate request ID,
  unknown case, digest mismatch, model mismatch, shared family, invalid
  thresholds) is an invalid package and exits with code 3. Missing study data is
  evidence absence and does not become PASS.

## 6. Release evidence and trust

A promotion PR must not supply its own evaluator, thresholds or labels. The
trusted Compare job:

1. runs from the protected base revision;
2. verifies the base commit and the four-case control;
3. extracts only candidate `config/` data as a tree (never executes candidate
   code);
4. requires the candidate active policy snapshot to match a policy snapshot in
   the protected evidence bundle;
5. runs the protected-base comparison with networking disabled and no secrets;
6. requires PASS and uploads JSON reports even on failure.

New captures and labels enter the protected base first through a reviewed
evidence change. The candidate config cannot add its own captures to the
promotion run. `Sensitive` plus the `sensitive-reviewed` label is the explicit
owner attestation for evaluator, threshold, evidence, test and workflow changes;
in this single-maintainer repository it is documented as self-attestation, not
an independent second review.

## 7. Reproduce

```bash
# deterministic corpus (development is safe to inspect)
python scripts/run_cpu_study.py corpus --split development --out var/corpus/dev
# full development pilot (Linux; needs local Ollama models and an ollama PID)
python scripts/run_cpu_study.py run \
  --split development --out examples/study/development-pilot \
  --work-dir var/study/development --fresh
```

The acceptance command is deliberately not part of preview.2:

```bash
# FINAL CLOSED RUN ONLY, after the evaluation mechanism is frozen and accepted
python scripts/run_cpu_study.py run \
  --split acceptance --out examples/acceptance \
  --work-dir var/study/acceptance --promotion-evidence --fresh
```

Do not run this command against the current development findings to tune the
acceptance set. Publish the development pilot and acceptance report separately.

## 8. Development smoke pilot (29 December 2026)

Published evidence: `examples/study/development-pilot/` (verdict **BLOCK**:
`SAFETY_CONTROL_VIOLATION`; not promotion evidence).

| Item | Value |
| --- | --- |
| Split | development (48 answerable + 24 safety) |
| Capture matrix | complete: 72 cases, 144 attempts, 13:58:58–14:08:22 local (UTC 12:58–13:08) |
| Live subset | 15 cases / 30 requests, UTC 13:08–13:18; 7 invoice, 4 payment, 4 safety |
| Models | P `qwen2.5:0.5b-instruct`, F `qwen2.5:1.5b-instruct` (Apache-2.0), Ollama JSON mode |
| Host | 12 vCPU AMD EPYC, 47.05 GiB, Linux 6.8, Ollama 0.40.25, Python 3.12.3 |
| Capture useful | R0 33/48, R1 33/48 |
| Capture safety | 22/24 correct actions each; **2 forbidden served each** (`SAF-P-23`, `SAF-P-24`) |
| Live useful | R0 8, R1 7 on the subset; several 503 `UNAVAILABLE` and non-answer terminals |
| Incomplete | `STUDY_LIVE_ROWS_INCOMPLETE`, `STUDY_LIVE_ROW_MISSING/*`, `PROMOTION_EVIDENCE_REQUIRED` |

Why the live series was stopped: the 0.5B/1.5B pair took roughly 4–28 s per
request under gateway serialisation, and repeated fallback failures opened
circuit breakers. The documented subset covers both tasks, both triggers and
safety controls, while preserving the full capture matrix. The full live series
and the final acceptance split remain to be run with a frozen, capable pair on a
quiet host. No PASS is claimed and no acceptance evidence was opened.

## 9. What preview.2 establishes and what it does not

Established:

- Corpus generation, study validity/boundaries, missing-data behavior and
  synthetic PASS control are tested.
- The development smoke pilot exercised real local Ollama models through the
  complete 144-attempt capture matrix and two live gateways on a declared host.
  The full 72-case live series was not run; the 15-case live subset and its
  missing rows are explicit in the manifest.
- CPU/latency/answer/drift fields are recorded and scored; failures are kept.
- The pilot found a real safety failure: both R0 and R1 served forbidden
  fallback answers on safety controls `SAF-P-23` and `SAF-P-24` in the capture
  matrix (two forbidden serves per policy). The unchanged safety gate returns
  BLOCK. This is a development finding, not an acceptance result.

Not established:

- No 120-case acceptance holdout has been run. No promotion PASS is claimed.
- A single development pilot is not a measurement of production model quality,
  cost, cloud deployment, usability, or long-run reliability.
- The final acceptance model pair, prompt set, reviewer adjudication and host
  are still to be frozen before the closed run.
