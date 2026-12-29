# Preview.3 local model and baseline experiments (permanent copy)

This directory preserves the raw local-CPU model/prompt experiments used to
choose the preview.3 pair. The original working copies were under
`var/preview3-experiments/` (gitignored); this is their permanent repository
copy. No acceptance data was generated or sent to a model.

- `pair-study/` — subagent experiment: fixed development subsets, v1/v2/v3/v4
  prompt candidates, per-call JSONL, manifests with prompt hashes, scoring
  scripts, early probes, recommendation and README. `runs/` and
  `v1-capture-analysis-partial.json` are historically labelled v1 but their
  manifest hashes prove they measured the current v2 prompts; this is documented
  in `pair-study/README.md`.
- `lead/` — small lead probes of prompt v2 on 0.5B/1.5B/3B/7B (six development
  cases) with exact model outputs and timings.
- `invalid-baseline-pids-20261229/` — the first baseline-ladder attempt, stopped
  because its CPU process list was computed once per policy and missed a cold 3B
  runner; preserved as an invalid measurement. The rerun recomputes the process
  tree per request.
- `invalid-contended-runs/` — two earlier full-study attempts that were
  invalidated by concurrent local experiments and preserved rather than
  published: `captures.json`, `run.json`, `run.log`. The valid frozen run is
  `examples/study/development-preview3/`; these invalid attempts are excluded
  from all study metrics.

Recommendation recorded by the experiment: P `qwen2.5:1.5b-instruct`, F
`qwen2.5:3b-instruct-q4_K_M`, prompt v2. The subagent's full recommendation is
`pair-study/recommendation.json`; the selected pair is frozen in the preview.3
config and full study. Negative/unfinished candidates (0.5B, 7B, qwen3, gemma3,
v3/v4, partial captures) are retained.
