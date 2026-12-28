# ADR 0005 — Protect main with Repository Rulesets and required checks

- **Status:** Accepted
- **Date:** 2026-12-28
- **Context:** The repository is public and single-maintainer at release time.
  Required reviews from a second person would make every merge impossible, but
  merging a policy change before checks complete would defeat the release gate.
- **Decision:** Use a repository ruleset named **Protect Main** targeting the
  default branch, enforced with:
  - pull request required (no direct pushes or force pushes);
  - deletion and non-fast-forward blocked;
  - required status checks `Validate`, `Compare`, `Refresh`, `Frontend` and
    `CodeQL`, with strict "up to date" checking;
  - zero required approving reviews for the single-maintainer bootstrap, with
    `CODEOWNERS` and a documented path to enable code-owner review when a second
    maintainer joins.
- **Consequences:** Every change to `main`, including maintainer changes, goes
  through a pull request whose required checks must pass. Workflow definitions
  and the evaluator are owned by `@SergeyGer`; CODEOWNERS auto-requests that
  review. The ruleset must be updated when required check contexts change.
