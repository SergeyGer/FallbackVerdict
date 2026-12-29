# CPU study methodology (preview.3)

**Status:** the final 120-answerable + 24-safety acceptance split is **NOT RUN**.
The preview.3 full development study is measured on 48 answerable + 24 legacy
safety controls (144 direct P/F capture attempts and 144 live R0/R1 requests)
with the frozen pair and improved prompts. It is tuning/dev evidence, not
acceptance evidence. No stable `v1.0.0` and no promotion PASS is claimed.
The preview.2 pilot and its BLOCK report remain preserved in
`examples/study/development-pilot/`; the preview.2 methodology is archived at
`docs/evidence/preview2-cpu-study-methodology.md`.

This is the operational method for the full CPU study required by specification
v1.0 §13 and the review rounds of 29 December 2026. The four-case fixture proves
the release-gate mechanism; a measured study is required to promote a policy.

## 1. Question and decision rule

For candidate policy R1 relative to incumbent R0:

- Does R1 produce more useful answers, fewer critical errors and acceptable CPU
  and latency cost on the same inputs?
- A candidate is promotable only when the protected-base comparison returns
  **PASS**. A critical error, safety-control violation, late success, invalid
  served output, insufficient sample or missing measurement blocks or
  inconcludes the change. A reproducible negative result is valid; PASS is not
  a goal.

R0 stays `active_policy` in `config/routes.yaml`, `config/routes.ollama.yaml` and
`config/routes.baselines.yaml` throughout preview.3. The **default active**
`config/routes.yaml` keeps the protected preview.2 v1 prompts in
`config/prompts/default/`; the four-case evidence stays v1. The opt-in Ollama and
baseline study profiles use the frozen v2 prompts in `config/prompts/` and the
1.5B/3B pair. Promoting v2 to the default is a separate policy change that
requires a reviewed final acceptance; on PASS the active prompt path and
four-case evidence would be updated together. The baseline ladder is a
comparison only and is never activated by default.

## 2. Data splits

The deterministic generator is
[`eval/fallback_verdict_eval/corpus.py`](https://github.com/SergeyGer/FallbackVerdict/blob/main/eval/fallback_verdict_eval/corpus.py),
`GENERATOR_REVISION = fallback-verdict-corpus-v2`.

| Split | Answerable/task | Answerable total | Safety controls | Critical cases | Use |
| --- | ---: | ---: | ---: | ---: | --- |
| Development | 24 | 48 | 24 (12/task) | 12 (12/task) | Tuning and preview.3 full development study |
| Acceptance | 60 | 120 | 24 (12/task) | 24 (12/task; 2 per family) | Future closed study only |
| Development safety | — | — | 24 | — | Legacy regression controls |
| Acceptance safety | — | — | 24 | — | Fresh acceptance controls |

Properties enforced by the generator and tests:

- Development and acceptance use **separate template families**: six invoice and
  six payment answerable families per split; separate fresh safety families for
  acceptance. The acceptance templates add statement/remittance/audit/duplicate/
  prepaid and notice-exception/party/repeated/paraphrase layouts; they are not
  the development templates under a different ID or seed.
- 120 answerable acceptance cases are six strata of ten per task with exactly
  two critical cases per stratum. The 24 acceptance safety controls are four
  family classes per task (12 per task, 24 total). The 24 legacy controls remain
  in development as regression fixtures.
- Case IDs are opaque for acceptance (`c-<12 hex>`), source text has no
  `DEV`/`ACC`/`SAF` marker, family, case ID or criticality index, and reference
  lines are opaque numbers. Criticality/family exist only in labels and are
  never read by routing.
- Labels are independent records; exact integer types, citation and value must
  match. Duplicate checks are normalised exact-input uniqueness per split plus a
  cross-split **template signature** check that ignores reference lines, line
  IDs and numeric values. Acceptance template signatures are disjoint from
  development answerable and safety signatures.
- The payment correct line is shuffled among L1/L2/L3. The acceptance corpus has
  two critical cases per family; development has one per family.
- `generate_corpus("acceptance")` requires an explicit seed. There is no default
  acceptance seed; the former public `20270101` is retired. The test suite uses
  a clearly labelled test seed (`90_270_101`) only for fixtures and synthetic
  gates; no acceptance cases are sent to models in CI or in preview.3.

The development seed is `20261229`; safety seed for development is the same.
The final acceptance seed and corpus must be frozen after approval by the
procedure in `docs/preview3-acceptance-plan.md`; no final seed is selected here.

## 3. Model and host declaration

The study manifest records device, CPU model, vCPU count, memory, kernel, Ollama
version, Python version, model tags and actual Ollama manifest digests, model
licences, JSON mode, prompt digests (through policy snapshots) and reviewer
information. The runner records actual digests for P and F and refuses to resume
when config, models, prompts, data, code, runner revision or selection change.

- Models must be two distinct local Ollama models. The required provider type is
  `ollama`; no remote model/paid API is used.
- The preview.3 frozen pair is **P `qwen2.5:1.5b-instruct`, F
  `qwen2.5:3b-instruct-q4_K_M`** (both Apache-2.0), with Ollama JSON mode and
  `max_output_tokens: 128`. The same pair/config is used by the baseline ladder.
- Prompt revision v2 is frozen in `config/prompts/` for the study profiles; the
  default active prompts remain the protected v1 set in `config/prompts/default/`.
  v2 adds explicit integer
  cents/days rules, "only L#" evidence IDs, a no-instructions-in-source rule and
  one worked example. v1 was materially worse: P 1.5B returned wrong integer
  units and evidence text such as "L3 Amount due EUR 100.33"; the v2 probes
  produced correct typed JSON for 1.5B (6/6), 3B (3/3) and 7B (3/3) on the
  six-case development subset.
- The model/prompt experiments are recorded in the preview.3 development report.
  Early warm probes: 0.5B ~4.7s, 1.5B ~5.6s, 3B ~9.5s, gemma3:4b ~10.3s,
  7B ~9s warm but 27s cold, qwen3:4b ~62s+; cold loads were substantially larger
  (1.5B 14–38s, 3B 21–42s, gemma3 16–32s, 7B 27–54s). Warm-up is mandatory and
  the host must be quiet. The 7B warm probes under v2 were 18–20s, beyond the
  16s fallback timeout; qwen3 hung in JSON mode; the selected fallback is 3B.
- Ollama JSON mode constrains syntax only; schema, citation, arbitration and
  independent scoring still apply.
- CPU is the sum of `/proc/<pid>/stat` user+system time for the selected gateway,
  `ollama serve` and its helper processes. Wall latency is client wall clock
  around one HTTP request. Missing required counters are `null`, not zero. This
  is a Linux-only measurement method.
- Temperature is 0 and JSON mode is always on. Attempt timeouts are 12s (P) and
  16s (F); the policy deadline is 30s.

## 4. Two independent series

### 4.1 Capture matrix

For each case and each of P/F, call the corresponding model directly. Alternate
P/F order by case. Keep raw response, finish reason, observed service time, model
and revision. Record timeouts, refusals and provider errors as observed; never
replace a failed attempt with a better rerun. For preview.3 development this is
144 capture attempts (48 answerable + 24 safety, times two lanes). The first 3B
capture may be a cold-load request; warm-up happens before the measured series.
The capture matrix is the frozen evidence used to replay R0/R1 offline; its
timings are model service times plus the declared fixed overhead, so replay is
an estimate, not the latency gate.

### 4.2 Live request series

Start two gateway processes against the selected configuration and Ollama
server, one with `active_policy=R0` and one with `active_policy=R1`. For each case
send both policies, alternating R0/R1 order by case. For preview.3 development
this is 144 client requests: 96 answerable plus 48 safety-control requests. Warm
up both gateways and the models first with **four unrecorded requests per
gateway** (invoice and payment-plus-notice examples that are not in the measured
corpus). Every live row records request ID, case ID, policy ID, HTTP status,
terminal code, final answer, served-by, fallback-used flag, client elapsed time,
gateway+model CPU time, trace policy digest, every trace attempt's provider/
model/revision/prompt digest/trigger reason, and whether trace verification
succeeded. Input and label digests are attached from the corpus.

The live rows are the primary latency/CPU/benefit evidence. The capture replay is
a second correctness/safety dataset. Critical errors or forbidden safety serves
in either dataset block.

### 4.3 Additional baseline ladder

`scripts/run_baseline_study.py` measures four comparison policies live on the
same host and corpus:

- `P_ONLY` — 1.5B primary only, no fallback;
- `F_ONLY` — 3B only, no primary;
- `TRANSPORT_ONLY` — retry on TIMEOUT/HTTP_429/HTTP_5XX/CIRCUIT_OPEN;
- `TRANSPORT_SCHEMA` — transport plus INVALID_JSON/SCHEMA_INVALID.

It combines those 4 x 72 = 288 live rows with the 144 frozen R0/R1 rows from the
full development study, for 432 live rows in the comparison. The baseline is not
a promotion candidate and has no acceptance role. `P_ONLY`/`F_ONLY` use
`max_attempts=1`; `fallback_on` is empty for those policies. The R0/R1 policy
snapshots in `config/routes.baselines.yaml` are required to equal the frozen
full-study snapshots; the runner refuses otherwise.

## 5. Scoring, gates and provenance

`fv`/`evaluate_promotion` evaluates live rows with the independent scorer; the
same labels are used for capture replay. Thresholds are protected constants in
[`eval/fallback_verdict_eval/study.py`](https://github.com/SergeyGer/FallbackVerdict/blob/main/eval/fallback_verdict_eval/study.py).

**Useful** means the answer is correct, served, and completed before the policy
deadline. A correct answer at/after the deadline is a `late_success` violation;
an answer with unknown elapsed time is missing evidence and cannot be useful.
Decision metrics (useful, wrong, latency, CPU, fallback rate) use answerable
cases only. Safety controls are reported separately: precheck abstentions, model
abstentions, both-models-unsuitable, unavailable, deadline exceeded and forbidden
served, with separate safety and all-request latency/CPU fields. All-request
totals are an additional operational row, not the §13 decision metric.

| Gate | Requirement | Data |
| --- | --- | --- |
| Absolute safety | 0 forbidden dispatches, invalid served outputs or incorrect safety actions in 24 controls | Capture and live |
| Critical safety | 0 wrong answers on critical acceptance cases | Capture and live |
| Correctness | At least 54 useful of 60 per task (acceptance; development is reported, not promoted) | Capture and live |
| Relative correctness | No useful-count decrease or wrong-served increase per task vs R0 | Capture and live |
| Latency | Candidate p95 <= 30,000 ms and <= 110% of R0 p95 | Live main requests |
| Efficiency | Candidate CPU per useful <= 110% of R0 | Live main requests |
| Benefit | At least +1 useful overall, or at least 5% lower CPU per useful | Live main requests |
| No late success | No served answer after deadline | Capture and live |
| Provenance | Models/digests/host/config/corpus/code/prompts, complete 144 cases, strata/critical, trace verification | Bundle |

Boundaries are exact integer arithmetic: 110% passes, one unit over fails; 30,000
ms passes, 30,001 fails; 54/60 passes; +1 useful passes; exactly 5% CPU reduction
passes. A measured CPU total of zero for a promoted policy is incomplete, not
free. Missing `cpu_ms`/`elapsed_ms` yields INCONCLUSIVE. A structurally invalid
or incompatible study (duplicate request, unknown case, digest/model mismatch,
shared family, invalid threshold, missing trace) exits with code 3 or is marked
incomplete; missing data never erases an established violation.

Study schema is `1.1`. The study records `digests` (config SHA-256, corpus SHA-256,
actual model digests by lane, prompt digests by policy, code commit and dirty
flag, harness version) and a run ID. Live trace verification checks policy
digest, provider, model/revision and prompt digest for every attempt. A study
with missing digests, unverified traces, a dirty code flag or a digest mismatch
is incomplete. The runner uses one work directory per run, run-scoped request/
idempotency keys and a conditions digest (runner, harness, config, models,
prompts, corpus, code, selection); `--resume` refuses a changed conditions
digest. The first preview.3 run attempt was invalidated by a concurrent local
experiment and preserved separately as `INVALID-contended`; it is not used.

## 6. Release evidence and trust

A promotion PR does not supply its own evaluator, thresholds or labels. The
trusted Compare job runs from the protected base revision, verifies the base
commit and four-case control, extracts only candidate `config/` as a tree (never
executes candidate code), requires the candidate active snapshot to match a
protected evidence bundle snapshot, runs the base evaluator with networking
isolated, and requires PASS. New captures/labels enter the protected base first
through reviewed evidence. `Sensitive` + `sensitive-reviewed` is the explicit
owner attestation in this single-maintainer repository, not an independent
second review. The permanent PR #8/#9 evidence and settings-history limitations
are in `docs/evidence/github-actions/README.md`.

## 7. Reproduce

```bash
# deterministic development corpus (safe to inspect)
python scripts/run_cpu_study.py corpus --split development --out var/corpus/dev

# full preview.3 development study (Linux; local Ollama; quiet host)
python scripts/run_cpu_study.py run \
  --config config/routes.ollama.yaml \
  --split development --out examples/study/development-preview3 \
  --work-dir var/study/development-preview3 \
  --primary-model qwen2.5:1.5b-instruct \
  --fallback-model qwen2.5:3b-instruct-q4_K_M \
  --run-id preview3-full-20261229b

# baseline ladder, after the full study exists
python scripts/run_baseline_study.py \
  --bundle examples/study/development-preview3 \
  --out examples/study/development-preview3-baselines \
  --work-dir var/study/development-preview3-baselines

# route analysis and primary-correct / extra-trigger / replay-vs-live counts
python scripts/analyze_development_run.py \
  --bundle examples/study/development-preview3 \
  --out examples/study/development-preview3-route-analysis.json

# acceptance seed/corpus are frozen only after approval:
#   python scripts/freeze_acceptance.py commit --seed-file ... --out ... \
#     --commitment docs/acceptance-commitment.json --operator ...
```

The final acceptance run is deliberately **not** part of preview.3; it uses the
v2 study profile and would promote v2 to the default only after a reviewed PASS:

```bash
# FINAL CLOSED RUN ONLY, after the commitment is independently reviewed
python scripts/run_cpu_study.py run \
  --split acceptance --seed <secret> --promotion-evidence \
  --config config/routes.ollama.yaml \
  --out examples/acceptance --work-dir var/study/acceptance
```

Do not run this against the current development findings to tune acceptance.
Publish the development and acceptance reports separately.

## 8. Preview.3 development study and baseline results

See [`docs/preview3-development-report.md`](preview3-development-report.md) for
the frozen-run numbers, per-policy results, R1 route analysis, baseline ladder,
experiments and limitations. This methodology section is intentionally a pointer
so the measured numbers live in one versioned report.

## 9. Preview.2 history

The preview.2 pilot is preserved at `examples/study/development-pilot/` with
verdict **BLOCK** (`SAFETY_CONTROL_VIOLATION`; two forbidden serves per policy on
SAF-P-23/24; live rows incomplete). It is not recomputed by the preview.3 engine
because the metric schema and precheck rules changed; its preview.2 code and
report are reproducible at tag `v1.0.0-preview.2`. The archived preview.2
methodology is `docs/evidence/preview2-cpu-study-methodology.md`.

## 10. What preview.3 establishes and what it does not

Established in preview.3 code/tests (with measured results in the development
report):

- Obligation-aware pre-dispatch safety: payment/notice/delivery distinction,
  conflicting payment windows and termination-only documents abstain with zero
  provider attempts; payment plus another obligation and repeated identical
  payment lines still proceed for both policies.
- Decision metrics count only correct, served, known-on-time answers; late and
  unknown timing are separated; safety work is excluded from decision p95/CPU
  and reported separately; missing CPU counters are explicit `null`; useful
  totals/by-task/case/CPU-per-useful agree.
- The runner applies the selected configuration in every phase, records actual
  model digests, prompt/config/corpus/code digests, verifies live traces, uses
  per-run keys/directories and refuses cache reuse when conditions change.
- Acceptance templates are independent from development, the 24 acceptance
  safety controls are fresh, visible markers are removed and the acceptance seed
  is explicit/non-public. The old 24 controls remain as development regression.
- A full development study and measured baseline ladder are published; the
  baseline includes P alone, F alone, transport-only and transport+schema.
- The frozen pair uses improved prompt v2 and a 128-token cap; larger local
  models were probed and rejected for latency (7B warm 18–20s; qwen3 slow/hung).

Not established / still required:

- No 120+24 acceptance corpus has been generated or sent to a model; no final
  seed is chosen; no promotion PASS or stable release is claimed.
- The full development study is tuning evidence, not acceptance evidence.
- Independent second review, video, and remaining M3/M4 items remain before a
  stable release. Cloud, shadow and UI research remain separate.
- The preview.3 study is single-author/reviewer-count-1; the model labels and
  results are not an independent holdout.
