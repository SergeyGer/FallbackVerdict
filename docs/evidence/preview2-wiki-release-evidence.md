# Release evidence and status

**Version:** `v1.0.0-preview.2` (prerelease; **not** stable `v1.0.0`) ·
**Specification:** v1.0 (28 December 2026) ·
**Harness / `fv --version`:** `1.0.0b2` ·
**Runtime:** Linux Python 3.12 CI, Linux Python 3.11 container (240 tests), Windows 3.11/3.12 CI, Node 22 Studio ·
**Active policy:** R0 · **R1:** blocked, not promoted ·
**Final acceptance study:** **NOT RUN**

Full evidence and reproduction commands are in the repository
[release evidence](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/release-evidence.md),
[CPU study methodology](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/cpu-study-methodology.md)
and [preview.2 review response](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/compliance-report-preview2.md).

## Profiles

| Profile | Status | What it proves |
| --- | --- | --- |
| Four-case offline replay | **BLOCK reproduced** | `fv verify` reproduces expected BLOCK; R0 2/4, R1 2/4; gains C021, losses C014; cost 1,200 vs 2,000 µ$. |
| Python tests | **PASS** | 240 tests; Linux 3.11/3.12 and Windows 3.11/3.12; strict scorer, missing-cell, measured-study, trusted-promotion, retention/outbox, Windows ports. |
| Frontend | **PASS** | 33 Vitest tests; npm audit and production build. |
| Gateway with fixture adapters | **PASS** | T01–T07, late-commit/504 replay, outbox quarantine/requeue, storage failure fail-closed. |
| Development smoke pilot | **RUN / BLOCK** | Complete 144-attempt capture matrix (72 development cases) + 15-case live subset on `qwen2.5:0.5b/1.5b`; `SAFETY_CONTROL_VIOLATION` on `SAF-P-23`/`SAF-P-24`; not acceptance evidence. |
| Local Ollama acceptance pair | **NOT RUN** | Final pair must be frozen before the closed run. |
| 120-case CPU acceptance study | **NOT RUN** | Required for a full promotion claim; acceptance split not opened. |
| Optional cloud profile | **NOT RUN** | No cloud claim. |
| Shadow evaluation worker | **NOT RUN** | Not wired in preview.2. |
| Studio usability target | **UNTESTED** | Research target, not measured. |
| CI / Code Scanning / Protect Main | **PASS / ACTIVE** | Trusted Compare, Sensitive and Windows required; ruleset no bypass; 0 open Code Scanning alerts. |
| Block-then-green demonstration | **PASS** | [PR #9](https://github.com/SergeyGer/FallbackVerdict/pull/9): R1 commit blocked only by Compare; R0 revert all eight checks green; open/unmerged. |

## Development smoke pilot

Evidence: [`examples/study/development-pilot/`](https://github.com/SergeyGer/FallbackVerdict/tree/main/examples/study/development-pilot).

- Capture matrix: 72 cases, 144 attempts; both R0 and R1 served forbidden
  fallback answers on `SAF-P-23`/`SAF-P-24` (2 per policy).
- Capture useful: R0 33/48, R1 33/48.
- Live subset: 15 cases / 30 requests; R0 8, R1 7 useful; several 503
  `UNAVAILABLE` and non-answer terminals.
- `STUDY_LIVE_ROWS_INCOMPLETE` and `PROMOTION_EVIDENCE_REQUIRED` remain. The
  pilot is **BLOCK** and not promotion evidence.
- Host: 12 vCPU AMD EPYC, 47.05 GiB, Linux 6.8, Ollama 0.40.25, Python 3.12.3;
  single reviewer, generated labels.

The full live series was stopped because the small model pair took c. 4–28 s per
request and opened circuit breakers. The final study needs a frozen capable pair,
a quiet host and the complete live series on the acceptance split.

## Trust and CI

- Required checks: `Validate`, `Compare`, `Refresh`, `Frontend`, `CodeQL`,
  `Sensitive`, `Windows (3.11)`, `Windows (3.12)`.
- `Compare` runs from the protected base with the base evaluator/labels/thresholds
  and four-case control; candidate `config/` is extracted as data and never
  executed. Reports upload on failure.
- `Sensitive` requires the owner `sensitive-reviewed` label for evaluator,
  threshold, evidence, test and workflow changes. It is self-attestation for a
  single maintainer, not independent review.
- GitHub's default public-repository `pull_request_target` block is handled by
  the repo Actions policy **Allow protected-base trusted gate**, scoped to
  `.github/workflows/trusted.yml`.
- Bootstrap exception: PR #8 repaired the first trusted implementation and was
  merged under a temporary repository-role admin bypass because its own base
  Compare was broken. The bypass was removed immediately; the ruleset has no
  bypass actors. No policy or acceptance criterion was approved under it.
- Code Scanning: 0 open alerts; secret scanning 0; Dependabot 0.

## Version mapping

| Surface | Value |
| --- | --- |
| GitHub tag/release | `v1.0.0-preview.2` |
| Python / `fv --version` | `1.0.0b2` |
| Studio npm | `1.0.0-preview.2` |
| Docker image | `1.0.0b2` |
| Schema / export format | `1.0` / `1.0.0` |

R0 remains active. Stable `v1.0.0` is not published until the final acceptance
study and the remaining M4 evidence exist.
