# ADR 0009 — Protected-base trusted promotion and sensitive attestation

- **Status:** Accepted
- **Date:** 2026-12-29
- **Context:** The preview.1 review found that candidate code, summaries, base
  policy comparison by name and stale evidence could influence promotion. The
  risk is a data-only PR that edits tests, evaluator, thresholds or labels to make
  a harmful policy look acceptable. GitHub also began blocking
  `pull_request_target` by default in public repositories (2 December 2026).
- **Decision:**
  - The required `Compare` gate runs from the protected base through
    `pull_request_target` with read-only permissions and no secrets. The base
    supplies evaluator, thresholds, labels, evidence and the four-case control.
  - A candidate contributes only its `config/` tree, extracted as data with
    `git archive`; candidate code is never installed or executed. The candidate
    active policy snapshot must already exist in protected evidence.
  - Evaluation runs under `unshare -n`; reports upload with `if: always()`. Base
    or candidate unreadable fails closed. The legacy helper also fails closed.
  - GitHub's event policy allows `pull_request_target` and `workflow_dispatch`
    only for `.github/workflows/trusted.yml`.
  - Changes to evaluator, thresholds, evidence, tests, schemas or workflows need
    the owner `sensitive-reviewed` label, read from the event. This is
    self-attestation for a single maintainer, not independent review.
- **Consequences:** Promotion evidence and evaluator changes must be merged into
  the protected base before a candidate can use them. A one-time owner bypass was
  used to repair the initial trusted gate (PR #8) because its own base Compare was
  broken; it was removed immediately and no policy or acceptance criterion was
  approved under it. Fork PRs run no candidate code in the trusted workflow.
