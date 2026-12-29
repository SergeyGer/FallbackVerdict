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
| Config | `config/routes.ollama.yaml` (SHA-256 `6d9711fc…`) |
| Models | P `qwen2.5:1.5b-instruct` (digest `65ec0654…`), F `qwen2.5:3b-instruct-q4_K_M` (digest `357c53fb…`), Ollama JSON mode |
| Prompts | v2 (`config/prompts/`); protocol in `docs/evidence/preview3-experiments/` |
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

<!-- RESULTS -->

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

<!-- BASELINE -->

## 6. R1 route, replay and outcome analysis

`scripts/analyze_development_run.py` reports: primary-correct capture count,
primary-served-correct count, R1 soft-trigger cases, soft-trigger-only cases,
live/capture route changes, live/capture gains and losses, and replay-vs-live
differences. The machine-readable output is
`examples/study/development-preview3-route-analysis.json`; the summary is
inserted below after the run.

<!-- ROUTE -->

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
