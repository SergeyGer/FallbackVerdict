# ADR 0002 — Freeze paired captures and replay offline

- **Status:** Accepted
- **Date:** 2026-12-28
- **Context:** A fallback policy can look good because nobody collected the
  alternative answer. Live model calls are nondeterministic, cost money and
  cannot be re-run in a clean checkout without credentials. Determinism matters
  more than reproducing every provider failure mode.
- **Decision:** The acceptance bundle stores the source catalogue, both synthetic
  captures per case, independent labels, policy snapshots, price/timing inputs,
  harness version and an expected report. Checksums cover every payload file.
  Replay uses an additive offline clock (recorded service and validation times
  plus one gateway overhead) and makes no network calls. A policy can only read
  captured cells in route order.
- **Consequences:** Missing capture cells are visible; a missing critical cell
  makes the comparison INCONCLUSIVE unless another complete critical case
  already proves a block. The replay command exits 1 for the expected BLOCK,
  while `verify` exits 0 when checksums and the expected report are faithfully
  reproduced. The teaching bundle is not promotion evidence; a complete
  acceptance run is still required for PASS.
