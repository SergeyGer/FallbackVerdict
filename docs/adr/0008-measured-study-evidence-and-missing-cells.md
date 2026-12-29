# ADR 0008 — Measured study evidence and missing-cell semantics

- **Status:** Accepted
- **Date:** 2026-12-29
- **Context:** The preview.1 review found that synthetic summaries, zero CPU
  values and incomplete samples could pass release gates, and that missing cells
  could erase a known safety or critical violation. The specification requires a
  full 120-case CPU study and makes the four-case bundle only a teaching fixture.
- **Decision:**
  - A promotion requires measured evidence: a capture matrix and a live series;
    `PROMOTION_EVIDENCE_REQUIRED` otherwise. The four-case bundle can never be
    promotion evidence.
  - Latency, CPU efficiency and benefit use the live series; capture and live
    series both feed correctness and safety. A critical or safety violation in
    either blocks.
  - Missing cells never erase an established violation: the result is BLOCK with
    the omissions listed. If only omissions remain, the result is INCONCLUSIVE.
    Full-sample numerical floors apply only to a complete sample.
  - Zero measured CPU is incomplete, not free. Missing `cpu_ms`/`elapsed_ms` is
    incomplete. A structurally invalid study file (duplicate request ID, unknown
    case, digest/model/threshold/family mismatch) exits as invalid (code 3).
  - Boundaries are exact integer arithmetic: 30,000 ms passes and 30,001 fails;
    110% passes and one unit over fails; 54/60 passes; +1 useful and exactly 5%
    CPU reduction pass.
  - Development and acceptance splits are generated deterministically and are
    disjoint. The acceptance split is not opened until the mechanism is accepted;
    no final acceptance PASS is claimed in preview.2.
- **Consequences:** The legacy four-case Compare cannot promote; a failed
  development pilot is a real result and blocks. The final study has to run the
  full live series with a frozen capable model pair. Synthetic PASS-control tests
  remain test scaffolding and are clearly labelled, not measured evidence.
