# GitHub Actions / PR #8 / PR #9 evidence snapshot

Captured on **2026-12-29** (Europe/Berlin; API snapshots around 17:20 local /
16:20 UTC) before the Preview.3 change. This directory preserves the available
JSON, summaries and logs for the preview.2 promotion-gate demonstration and the
one-time bootstrap exception. It is a snapshot, not a claim of independent
review.

## PR #9 — block-then-green demonstration (open; do not merge)

PR: https://github.com/SergeyGer/FallbackVerdict/pull/9 — evidence-only demo; the
body explicitly says **do not merge**. It stays open with both commits and their
check runs.

- Negative commit `5a70141` (R1 active): Trusted gate run
  [52529630312](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52529630312)
  — Compare **failure** at `2026-12-29T13:22:16Z`.
  Promotion verdict **BLOCK**: reasons `CRITICAL_WRONG/C014`,
  `COST_INCREASE_OVER_10_PERCENT`; incomplete `PROMOTION_EVIDENCE_REQUIRED`.
  The artifact `trusted-compare` (id `18147452715`, 7,389 bytes) was downloaded
  and is preserved in `pr-9/artifacts/negative/`: `promotion-result.json`,
  `promotion-report.json`, `compare-report.json`, `summary.md`. The artifact
  expires **2027-01-12T13:22:11Z**; the permanent copy here survives expiry.
- Green commit `f281d86` (revert to R0): Trusted gate run
  [52530095511](https://github.com/SergeyGer/FallbackVerdict/actions/runs/52530095511)
  — Compare **success** at `2026-12-29T13:24:53Z`. The artifact
  `trusted-compare` (id `18147383258`, 3,882 bytes) is in
  `pr-9/artifacts/green/`; it expires **2027-01-12T13:24:49Z**.
- PR and run metadata: `pr-9/pr.json`, `pr-9/runs.json`,
  `pr-9/jobs-*.json`; Compare/Sensitive logs: `pr-9/logs/`.
- The job logs are the raw GitHub-hosted-runner logs (BOM removed), scanned for
  `ghp_`, `ghs_`, `github_pat_`, `Bearer`, `.git-token` and `Authorization:` —
  no credential strings were found. They contain public repository/run metadata
  but no tokens. The PR #9 author is the repository owner.

## PR #8 — bootstrap exception and current state

PR: https://github.com/SergeyGer/FallbackVerdict/pull/8 — merged
`2026-12-29T13:10:20Z` (merge commit `140a188`). `merged_by` is the repository
owner (`SergeyGer`).

- The first Trusted gate attempt for head `20eb673` was **cancelled**
  (run `52527253604`, 13:07:57Z) and the retry **failed** (run `52527261715`,
  13:08:00Z): the base Compare raised
  `UNEXPECTED_TRUSTED_ERROR: a bytes-like object is required, not 'str'` from the
  old base evaluator's `git archive` handling. The Sensitive job passed.
- PR #8 repaired the bootstrap and the archived binary/text handling. Because
  its own base Compare was the broken one, it was merged under a **temporary
  repository-role admin bypass**. The owner accepted this exception as
  **one-time**; any future temporary weakening/expansion requires prior user
  approval.
- The current ruleset snapshot (`settings-2026-12-29/ruleset-current.json`) has
  `bypass_actors: []` and `enforcement: active`; its `updated_at` is
  `2026-12-29T14:10:25+01:00` (13:10:25Z), five seconds after the merge. The
  merge-commit push runs `52527670491`, `52527670515`, `52527670606` completed
  successfully at 13:10:22Z.
- `pr-8/logs/compare-failed.log` and `pr-8/logs/sensitive-success.log` are the
  available failed/retry logs. The cancelled jobs' log blobs are unavailable
  (`BlobNotFound`); their job/run metadata is preserved in `pr-8/`.
- No bypass actors remain in the current snapshot. The admin-bypass event itself
  is not independently retrievable from the Actions API; it is recorded here
  from the owner's accepted attestation and the merge/ruleset timestamps.

## Current settings snapshot and limitations

`settings-2026-12-29/` contains the API-readable current state:

- `ruleset-current.json`: **Protect Main**, active, no bypass actors;
  required checks `Validate`, `Compare`, `Refresh`, `Frontend`, `CodeQL`,
  `Sensitive`, `Windows (3.11)`, `Windows (3.12)`; pull request, linear history,
  squash merge, resolved review threads, strict up-to-date checks,
  `require_extra_approval_for_unattributed_changes: true`.
- `actions-permissions.json`: Actions enabled, `allowed_actions: all`,
  `sha_pinning_required: false`.
- `actions-workflow-permissions.json`: default workflow permissions `read`;
  `can_approve_pull_request_reviews: false`.
- `branch-protection-current.json`: GitHub's legacy branch protection reports
  "Branch not protected" (protection is via the repository ruleset).
- `trusted.yml`: snapshot of `.github/workflows/trusted.yml` at the snapshot
  commit; `pull_request_target` and `workflow_dispatch`, base checkout, candidate
  config extracted as data, `unshare -n`, reports uploaded with `if: always()`.
- `superseded-target-runs.json`: the PR #11 Trusted gate run `52531856063` was
  cancelled at 13:34:35Z and replaced by `52531865296`, which completed success
  at 13:34:38Z. This is a normal superseded-run cancellation, not a policy
  bypass.

**Not available / limitations:**

- GitHub's REST API does not expose a settings-change history for repository
  Actions policy, rulesets, or the "Allow protected-base trusted gate" event
  policy. Only the current snapshots above are available; the earlier state is
  documented from the owner's accepted record.
- The "Allow protected-base trusted gate" event policy is a GitHub UI policy;
  the API returned no readable object for it. The workflow trigger snapshot and
  the accepted owner attestation are the available evidence. No settings
  history is invented.
- The admin bypass/removal is not an audit-log export in this snapshot; the
  current no-bypass ruleset and the merge timestamp are verifiable, the removed
  grant itself is owner-attested.
- Logs for cancelled jobs are unavailable from GitHub (`BlobNotFound`).
- The Sensitive check is **owner self-attestation** via `sensitive-reviewed`, not
  an independent second review. The PR #9 demo and the automated checks were
  authored/run by the maintainer. Preview.3 has not yet received the independent
  second review or video required before a stable release.

## Session identity and scope

- Snapshot scope: repository `SergeyGer/FallbackVerdict`, PRs #8/#9, their
  Trusted gate and CI runs, and repository Actions/ruleset settings.
- Snapshot host/time: local workspace at 2026-12-29 ~17:20 Europe/Berlin
  (16:20 UTC); GitHub API timestamps are UTC.
- These are public-repository metadata and logs. No tokens, credentials,
  private artifacts or non-public data are included. The maintainer's public
  GitHub handle appears because it is part of the public PR/API records.
