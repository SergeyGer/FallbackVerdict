# ADR 0001 — Keep runtime checks separate from independent scoring

- **Status:** Accepted
- **Date:** 2026-12-28
- **Context:** The product must distinguish "this answer may be served" from "this
  answer is correct". I017 is schema-valid but wrong; C014 has two citations that
  pass the runtime duration check while only one answers the payment question.
  If scoring borrowed routing checks, a route that accepts a wrong answer could
  also make that answer look correct.
- **Decision:** Runtime checks live in `backend/fallback_verdict/contracts.py`.
  The independent scorer lives in `eval/fallback_verdict_eval/scorer.py` and
  imports neither the router nor the runtime checks. Labels live in a separate
  file and are loaded only by the evaluation/CLI process. The route worker and
  fixture adapter never read `labels.json`.
- **Consequences:** A citation can pass runtime validation and fail independent
  scoring; C014's R1 path demonstrates this. CI includes a test for a correct
  answer rejected by a deliberately faulty validator. A new task must supply
  parser, strict schema, runtime checks, label format, independent scorer and at
  least one passing and one failing case.
