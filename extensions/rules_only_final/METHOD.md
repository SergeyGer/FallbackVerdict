# RULES_ONLY final-corpus extension — frozen method (preview.4 code)

**Purpose:** measure the already-implemented preview.4 RULES_ONLY extractor on the
same 144 frozen final-acceptance cases without any LLM call, as a separate
extension to the approved R0/R1 final run.

## Boundary

- Base artifacts are unchanged: revision `cc0e08b`, code tree
  `82f5a25b48c5b9fda552d50aa3544b011a23b165e011f0863339c7fb40949715`,
  commitment SHA-256 `c521264b...`, review record SHA-256 `635ed6b4...`.
- The base corpus, source order, labels and seed are the same frozen private
  artifacts; no case, label, seed, threshold or prompt is changed.
- No R0/R1 frozen code or commitment is modified. The extension runner is a new
  harness outside the frozen code-tree paths; it imports the frozen preview.4
  gateway, RULES_ONLY policy, prechecks, runtime checks and independent scorer.
  The RULES_ONLY algorithm and `config/routes.baselines.yaml` are the existing
  preview.4 implementation, not tuned on the closed documents.
- No LLM call is made by this extension. The gateway is started for active policy
  `RULES_ONLY` (providers `rules_p`/`rules_f`, type `rules`, zero prices,
  `max_attempts: 1`, `fallback_on: []`). The two local Qwen models are not
  dispatched. All request rows and traces must show only rule-provider attempts;
  safety controls must show precheck ABSTAIN with zero attempts. The local
  Ollama server process is included in the CPU snapshot only; it never receives
  a request from this extension.
- The extension uses the same contracts, precheck, runtime checks, independent
  scorer and separate main/safety accounting as the frozen study. Metrics are
  `useful`/`wrong`/abstain/error, safety 24, latency p50/p95, CPU total and
  CPU/useful; the 120 answerable and 24 safety controls are reported separately.

## Frozen measurement

- Cases: all 144 frozen final cases (120 answerable: 60 invoice + 60 payment;
  24 safety; 24 critical already inside the 120), same order.
- Requests: 144 measured client requests to `RULES_ONLY`; 2 separate warm-up
  examples are counted and reported separately and are not in the 144.
- The rules-only series is run separately from the R0/R1 final run. The R0/R1
  final run is not restarted, modified or rerun for this extension.
- Results are analyzed only after both the final R0/R1 series and this
  RULES_ONLY series finish. The RULES_ONLY result does not retroactively change
  R1 admission criteria or the frozen thresholds.

## Commitment and verification

`rules-only-final-commitment.json` binds the base commitment/review/code tree,
the frozen corpus/source/order/label hashes and seed commitment, the
`routes.baselines` config and RULES_ONLY policy digest, the extension runner
hash, this method hash, the host, thresholds and the zero-LLM rule. The runner's
`verify` subcommand checks every binding before any request; `run` refuses if
verification fails. The seed, corpus, labels, raw rows and extension RAW results
stay private; only aggregates and per-case outcomes approved for the final report
may be published.

## Independence from the reviewed labels

The extension uses the existing preview.4 algorithm and frozen label file only
for scoring; no closed label or reviewer artifact is used to change the
extractor, prompt, thresholds or policy. No model is tuned.
