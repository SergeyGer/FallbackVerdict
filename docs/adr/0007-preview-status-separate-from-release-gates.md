# ADR 0007 — Publish preview status without overclaiming

- **Status:** Accepted
- **Date:** 2026-12-28
- **Context:** The v1.0 specification requires M1–M4, a real CPU study and an
  optional cloud profile. The current implementation has a complete offline
  replay, gateway, Studio, CI and release gates, but no measured 120-case model
  study, no cloud deployment and no usability study.
- **Decision:** Label the release **v1.0.0 preview**, reproduce the four-case
  BLOCK, publish explicit statuses (`REPRODUCED`, `NOT RUN`, `UNTESTED`) and do
  not treat fixture green as promotion evidence. The provider study and cloud
  profile remain visibly `NOT RUN` until real captures are reviewed and frozen.
- **Consequences:** A reviewer can reproduce the core decision and inspect the
  full software path today. PASS promotion remains unavailable until real
  acceptance evidence exists. This is a release decision, not a repository
  completeness claim.

## Preview.2 update (2026-12-29)

Preview.2 keeps the preview label and adds the review-response fixes, measured
study gates, protected-base trusted promotion, a development smoke pilot and
Windows CI. The final 120-case acceptance study, cloud profile and usability
target remain NOT RUN. The development smoke pilot is BLOCK on a safety-control
violation and is not a promotion claim. Stable `v1.0.0` is still not published.
