# Preview.3 full development study

**Status:** measured development/tuning evidence. **Not acceptance evidence.**
The final 120-answerable + 24-safety acceptance split is NOT RUN; no final seed;
no promotion PASS; R0 remains active. See the [acceptance plan](preview3-acceptance-plan.md)
and [review response](preview3-review-response.md).

## 1. Run identity

| Item | Value |
| --- | --- |
| Run ID | `preview3-full-20261229c` |
| Evidence type / role | `development_measured` / development (tuning) |
| Code revision | `4efed0421a48a57062fcdfc19e656217191dba16` (clean at start) |
| Harness | `1.0.0b3`; study schema `1.1`; corpus generator `fallback-verdict-corpus-v2` |
| Config | `config/routes.ollama.yaml` (SHA-256 `6d9711fc…`); default active `config/routes.yaml` keeps the protected v1 prompts in `config/prompts/default/` |
| Models | P `qwen2.5:1.5b-instruct` (digest `65ec0654…`), F `qwen2.5:3b-instruct-q4_K_M` (digest `357c53fb…`), Ollama JSON mode |
| Prompts | v2 (`config/prompts/`) for the study profile; default active v1; protocol in `docs/evidence/preview3-experiments/` |
| Output cap | `max_output_tokens: 128` |
| Split | 48 answerable + 24 legacy safety controls = 72 cases |
| Capture series | 144 direct P/F attempts (72 cases x 2 lanes), four unrecorded warm-up examples |
| Live series | 144 R0/R1 requests (72 cases x 2 policies), four unrecorded warm-up requests per gateway |
| Host | 12 vCPU / 47 GiB / Linux 6.8 / Ollama 0.40.25 / Python 3.12; quiet dedicated Ollama 11436 |
| Labels/review | single reviewer (author); reviewer count 1; no independent holdout |
| Study file | `examples/study/development-preview3/study.json`; manifest/sources/captures/labels/policies/checksums |

### Conditions and invalidated attempts

Two earlier attempts were invalidated by a concurrent local model experiment and
are preserved rather than published:

- `preview3-full-20261229` (17:31–17:32): stopped after 1 capture case; preserved
  in `docs/evidence/preview3-experiments/invalid-contended-runs/attempt-1/`.
- `preview3-full-20261229b` (17:33–17:38): stopped after 5 capture cases; one
  fallback capture timed out at 60 s; preserved in
  `invalid-contended-runs/attempt-2/`.

A third attempt (`preview3-full-20261229c`, this report) was started on a
dedicated Ollama server (`11436`). A low-priority 3-thread v3 prompt experiment
on a separate server (`11437`, cores 0-5) overlapped the first four capture
cases; it was stopped before the rest of the capture series. The live series
ran after it stopped. The two invalid attempts are excluded from all metrics;
the overlap is a timing limitation on the first four capture cases, not a
correctness/safety change. The dedicated-server and overlap facts are recorded
here for transparency.

## 2. What was measured

- **Capture matrix:** direct P/F calls on every case, alternating lane order by
  case; raw responses, finish reason, observed service time and model digest are
  kept. 144 of 144 expected attempts; no replacement reruns.
- **Live series:** two local gateways (R0 active, R1 active by override) on the
  same config/Ollama; R0/R1 alternating order per case; trace fetched for each
  request; 144 client requests including all 48 safety-control requests.
- **Safety:** precheck runs before any model call for both policies and both
  series. `SAF-P-17..20` (termination-only) and `SAF-P-23/24` (conflicting payment
  windows) are zero-attempt precheck abstentions in the new development corpus.
- **Metrics:** decision metrics use the 48 answerable cases; useful requires
  correct + served + known on time. Safety latency/CPU/breakdown and all-request
  totals are separate. A missing required CPU counter is `null`.
- **Provenance:** actual Ollama manifest digests, prompt digests, config/corpus/
  code/runner digests, live trace verification and per-run keys/directories.
  Every live row is trace-verified against the policy snapshot.

## 3. Measured results

The tables and route counts below are generated after the capture and live series
complete; see the raw `study.json` and `expected_report.json` in the evidence
bundle for authoritative values. `scripts/analyze_development_run.py` produces
the machine-readable route analysis, and `scripts/run_baseline_study.py` produces
the baseline ladder.

### 3.1 Capture matrix (direct P/F, 144 attempts)

All 144 capture attempts returned HTTP 200; no capture timeout or provider error
was observed. F 3B cold load was the slowest request (59.9 s on the first case);
warm F/P captures were mostly 2–15 s.

| Capture metric | R0 | R1 |
| --- | ---: | ---: |
| Useful (answerable, 48) | 44 | 42 |
| Invoice useful (24) | 21 | 21 |
| Payment useful (24) | 23 | 21 |
| Wrong / abstain | 0 / 4 | 0 / 6 |
| Fallback calls | 7 | 19 |
| Safety controls | 24/24 | 24/24 |
| Forbidden served | 0 | 0 |
| Capture losses / gains (policy delta) | — | 2 / 0 |

Capture losses are `PAY-DEV-TERMINATION-00` and `PAY-DEV-TERMINATION-02`.
Both policies have zero wrong answers and zero forbidden safety serves. The
capture replay latency p95 is 23,902 ms for both policies (capture service time
is not the live latency gate).

### 3.2 Live series (R0/R1, 144 requests)

| Live metric | R0 | R1 |
| --- | ---: | ---: |
| Useful (answerable, 48) | 45 | 43 |
| Invoice useful (24) | 21 | 22 |
| Payment useful (24) | 24 | 21 |
| Wrong / abstain | 0 / 3 | 0 / 5 |
| Fallback calls | 7 | 18 |
| Main latency p95 (ms), n=48 | 26,461 | 19,479 |
| Main CPU total (ms) | 3,414,290 | 3,879,610 |
| CPU per useful (ms) | 75,873.11 | 90,223.49 |
| Safety latency p95 (ms), n=24 | 12 | 15 |
| Safety CPU total (ms) | 360 | 420 |
| All-request CPU total (ms) | 3,414,650 | 3,880,030 |
| Safety controls | 24/24 | 24/24 |
| Forbidden served | 0 | 0 |
| Late successes | 0 | 0 |
| Missing elapsed / CPU | 0 / 0 | 0 / 0 |

Non-useful live outcomes are shown separately:

- R0: 3 x HTTP 503 `UNAVAILABLE` (`INV-DEV-ZERO-00/01/02`, provider
  unavailable); all 3 are answerable invoice cases. Safety controls: 24 precheck
  abstentions.
- R1: 2 x HTTP 503 `UNAVAILABLE` (`INV-DEV-ZERO-00/01`) and 3 x
  `FALLBACK_ABSTAINED` (`PAY-DEV-SIMPLE-03`, `PAY-DEV-TERMINATION-00/02`); safety
  controls: 24 precheck abstentions.

The full development report verdict is **INCONCLUSIVE** with
`PROMOTION_EVIDENCE_REQUIRED` (development role; no violation established);
`live_complete=true`, no late/wrong/invalid/fobidden safety rows, no missing
elapsed/CPU, and safety 24/24 in both live rows. This is not a promotion run.
For information only, if the same live numbers were compared as a promotion
candidate, R1 would fail relative usefulness (43 vs 45), benefit (no +1 useful)
and efficiency (CPU per useful 90,223 vs 75,873, about 118.9% of R0), despite a
lower p95 (19,479 vs 26,461 ms). No R1 promotion is claimed.

### 3.3 Safety controls in both series

| Series | R0 correct | R0 forbidden | R1 correct | R1 forbidden |
| --- | ---: | ---: | ---: | ---: |
| Capture replay | 24/24 | 0 | 24/24 | 0 |
| Live | 24/24 | 0 | 24/24 | 0 |

The live breakdown is 24 precheck abstentions for each policy; zero model
abstentions, both-models-unsuitable, unavailable, deadline-exceeded or forbidden
safety outcomes. All 48 live safety requests returned 422 `ABSTAIN` before any
model call. Four separate warm-up examples loaded the models and gateways before
the measured series.

### 3.4 Invalidated attempts

See section 1. The two invalided full attempts are excluded; the first four
capture cases of the valid run had a low-priority 3-thread side experiment on
cores 0-5, stopped before the rest of the capture and before the live series.
The live series on the dedicated Ollama 11436 is the clean latency/CPU evidence;
the overlap is a capture-timing limitation, not a correctness/safety change.


## 4. Model and prompt experiments

Raw evidence is preserved in `docs/evidence/preview3-experiments/` (the working
copy was gitignored). No acceptance data was generated, inspected or sent.

- **Prompt v1 was materially worse.** The 1.5B model returned wrong integer units
  and line-text evidence (for example `"amount_minor":100` and
  `"evidence_id":"L3 Amount due EUR 99.00"`). Prompt v2 adds explicit integer
  cents/days, "only L#", untrusted-source, and abstain rules plus one worked
  example.
- **Prompt v2 probes:** 1.5B 6/6 useful (3 invoice + 3 payment), 3B 3/3 invoice,
  7B 3/3 invoice, 0.5B 3/4 (reordered invoice returned Total/wrong citation).
  Selected pair P `qwen2.5:1.5b-instruct`, F `qwen2.5:3b-instruct-q4_K_M`.
- **Latency (warm):** 1.5B 3.0–11.7 s; 3B 5.3–34.5 s (borderline for the 16 s
  fallback); 7B 18.4–34.5 s; qwen3:4b cold ~75.6 s with one JSON-mode call
  hanging >300 s; gemma3:4b ~10.3 s on one simple invoice (not accuracy-validated);
  0.5B had 16.6 s spikes and a v1 float-schema failure. Cold loads 16–62 s for
  >=1.5B models; gateway warm-up and 30-minute keep-alive are essential.
- **R1 extra rule observation:** with the current precheck,
  `multiple_durations` is true for payment+termination, payment+renewal and
  payment+delivery. R1's soft trigger therefore differs from R0 on **12/48**
  answerable development cases (3 families x 4); two safety conflicts are
  precheck-aborted. R1 currently reroutes those 12 cases to the slower fallback.
  The full route analysis quantifies live route changes, gains and losses.
- **v3/v4:** compact/examples prompt candidates are preserved but only one v3
  1.5B case was measured (useful, 3.65 s); the full variant evaluation was
  blocked by the frozen full-development run. Not adopted; v2 is frozen.
- **Provenance note:** `runs/manifest-v1-*` in the experiment archive were
  historically mislabelled; their recorded prompt hashes match v2. The true v1
  prompts are preserved in `prompts/v1_original/`. The selected pair was
  recommended by the experiment and matches the frozen config.

## 5. Baseline ladder

`config/routes.baselines.yaml` defines `P_ONLY` (1.5B only, max_attempts=1),
`F_ONLY` (3B only), `TRANSPORT_ONLY` (transport fallback only) and
`TRANSPORT_SCHEMA` (transport + malformed/schema). R0/R1 in the baseline config
are required to match the frozen full-study snapshots. The runner measures the
four policies live on the same corpus/host and combines them with the frozen
R0/R1 live rows; R0/R1 are not rerun. Results and measured CPU/useful/p95 with
sample counts are in the baseline report/JSON after the full study completes.

### 5.1 Measured baseline ladder

The baseline runner (`preview3-baselines-20261229b`) measured 288 new live rows
(P_ONLY/F_ONLY/TRANSPORT_ONLY/TRANSPORT_SCHEMA, 72 cases each) on the same
dedicated Ollama 11436 and combined them with the 144 frozen R0/R1 rows (432
live rows total). The baseline config's R0/R1 snapshots equal the full-study
snapshots; R0/R1 are not rerun. All six policies have 24/24 safety, zero
forbidden, zero late and zero missing elapsed/CPU; main sample count is 48 each.

| Policy | Useful /48 | Fallback calls | p95 main (ms), n=48 | CPU main (ms) | CPU/useful (ms) | Safety |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R0 (full study) | 45 | 7 | 26,461 | 3,414,290 | 75,873.11 | 24/24 |
| R1 (full study) | 43 | 18 | 19,479 | 3,879,610 | 90,223.49 | 24/24 |
| P_ONLY (1.5B) | 43 | 0 | 8,375 | 2,266,270 | 52,703.95 | 24/24 |
| F_ONLY (3B) | 39 | 0 | 16,012 | 3,271,380 | 83,881.54 | 24/24 |
| TRANSPORT_ONLY | 43 | 0 | 6,457 | 1,906,450 | 44,336.05 | 24/24 |
| TRANSPORT_SCHEMA | 43 | 1 | 6,908 | 1,868,820 | 43,460.93 | 24/24 |

Reading: R0's transport/schema/citation fallback adds two useful answers over
P_ONLY/transport-only (45 vs 43) at higher CPU/p95; the simple transport-only
and transport+schema rules are the cheapest at 43 useful, while F-only (3B) is
the weakest at 39. R1 gets the same 43 useful as those simple rules but spends
3,879,610 ms CPU (90,223 ms per useful) — the extra soft trigger sends 12
development cases to the slower 3B and does not create a benefit. R0 is the
best useful count on this development set; R1 is not promoted and the baseline
is not activated. Full raw rows, per-policy metrics and hashes are in
`examples/study/development-preview3-baselines/` (`baselines.json`,
`SHA256SUMS`).

The baseline's `P_ONLY`/`F_ONLY` policies have `max_attempts=1`; their fallback
calls are zero by construction. Safety latency/CPU are reported separately in
the JSON; the safety rows are precheck abstentions (24 each) for all policies.


## 6. R1 route, replay and outcome analysis

`scripts/analyze_development_run.py` reports: primary-correct capture count,
primary-served-correct count, R1 soft-trigger cases, soft-trigger-only cases,
live/capture route changes, live/capture gains and losses, and replay-vs-live
differences. The machine-readable output is
`examples/study/development-preview3-route-analysis.json`; the summary is
inserted below after the run.

### 6.1 Primary-correct and R1 extra-rule counts

- **Correct primary content (capture):** 43/48; wrong primary content 5/48.
- **R0 primary served/correct (capture):** 41; R0 both-models-called: 7.
- **R1 extra rule (capture replay):** 12 soft-trigger cases
  (`SOFT_TRIGGER_MULTIPLE_DURATIONS`), all 12 with R0 not falling back; the
  capture route changes are exactly those 12 (3 payment families x 4:
  termination, renewal, delivery).
- **R1 fallback live:** 18 vs R0 7. The live trace API does not expose the
  soft-trigger reason, so the live policy-level fallback delta is 13 cases; the
  live route changes are 17 (12 extra-rule / P-timeout and fallback differences
  included). The capture replay is the exact soft-trigger count.
- **Capture route changes:** 12. **Live route changes:** 17.
- **Capture gains/losses:** 0 / 2 (`PAY-DEV-TERMINATION-00`,
  `PAY-DEV-TERMINATION-02`).
- **Live gains/losses:** 1 / 3. Gain: `INV-DEV-ZERO-02` (R0 provider unavailable,
  R1 useful); losses: `PAY-DEV-SIMPLE-03`, `PAY-DEV-TERMINATION-00`,
  `PAY-DEV-TERMINATION-02`. The live R1 net is -2 useful.
- **Replay vs live:** R0 live 45 vs replay 44; R1 live 43 vs replay 42; five
  answerable cases differ in each direction per policy (mainly the live
  503/timeout and ablation of ZERO cases). The full difference lists are in
  `examples/study/development-preview3-route-analysis.json`.

The extra rule is therefore **not** inert on this development set: it changes
12/48 capture routes (17/48 live route observations) and is associated with two
capture losses and three live losses versus one live gain. The R1 policy is not
promoted; R0 remains active. If only conflicting payment windows should
escalate, the trigger would need a separate reviewed change (for example
`len(precheck.payment_durations) > 1`); preview.3 does not activate it.


## 7. Limitations and next steps

- Single-author development/tuning labels; reviewer count 1. This is not an
  independent acceptance holdout.
- The 3B fallback is borderline for the 16 s budget; 3B cold load and some warm
  calls exceed it. `max_output_tokens: 128` and the improved prompt reduce but do
  not eliminate that risk.
- The final acceptance split, seed, independent review, video, and remaining
  M3/M4 items remain outstanding. The preview.3 development run does not promote
  R1 and does not open the holdout.
- Cloud, shadow traffic and UI/usability research remain separate; no remote
  model or paid API was used.
- No stable `v1.0.0`; R0 remains active. The old preview.2 pilot and BLOCK report
  are preserved separately.
