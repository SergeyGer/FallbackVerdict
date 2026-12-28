# Glossary

| Term | Meaning |
| --- | --- |
| **P / F** | Primary and fallback lanes. P is checked first; F may be considered once under the policy's recoverable failure or soft trigger. No third attempt exists. |
| **R0 / R1** | Baseline and candidate policy snapshots. R1 changes only `escalate_on_multiple_durations` in the reference configuration. |
| **Soft trigger** | R1's rule that replaces a runtime-valid P answer when the payment contract has two or more distinct durations. |
| **Runtime check** | Deterministic guard deciding whether an answer may be served: grammar, shape, citation, reconciliation. It never sees labels. |
| **Independent label** | Separate authoring record with expected action, acceptable value, accepted line pairs, severity and rationale. |
| **Gold** | The independent label's expected value/pairs; not available to route workers or adapters. |
| **Useful** | Independently correct and returned within the deadline. |
| **Wrong-served** | An answer was served but did not match the independent label. |
| **Abstain** | No completed answer; includes precheck abstention, both rejected, insufficient time and expected stops where labelled. |
| **Gain / loss** | Useful ↔ not-useful change between policies. Coverage/abstention shifts are reported separately. |
| **Gross rescue** | Wrong P corrected by a valid, useful F. |
| **Harmful replacement** | Correct P replaced by a wrong F (C014 under R1). |
| **Preventable abstention** | No answer served although a captured lane would have been useful and was eligible to be attempted. |
| **Promotion evidence** | Complete acceptance run with all gates; a teaching fixture cannot supply it. |
| **Bundle** | Versioned evidence directory: manifest, sources, captures, labels, policies, expected report, checksums. |
| **Cell** | A case/lane capture (for example `C014/F`). Missing cells are visible and can make a result INCONCLUSIVE. |
| **Evidence type** | `authored_fixture` or another explicit provenance label shown wherever a public example is displayed. |
| **Offline clock** | Additive recorded service/validation time plus one gateway overhead; not measured latency. |
| **Reservation** | Integer microdollar upper bound held against request/daily/external budgets before dispatch. |
| **Settlement** | Reconciliation of a reservation against actual usage; unknown usage retains the reservation. |
| **UNKNOWN** | Recovery state for an unfinished request/attempt after a crash. Never automatically reissued. |
| **Outbox** | Durable event metadata committed with terminal state; drained by a separate worker. |
| **Idempotency-Key** | Caller-scoped key (16–96 printable ASCII) binding a request digest and policy for 24 h. |
| **Operator** | A token role that can read all traces but cannot run inference. |
| **Owner** | A token role that can run authorised inference and read its own traces. |
| **Synthetic catalogue** | Exact server-side source match required for a remote egress path; a client header cannot claim it. |
| **Context-free replay** | Re-evaluating both policies on the same frozen captures without new model calls. |
| **Family** | Template family used for paired bootstrap resampling in a full study. |
| **Verdict** | `PASS`, `BLOCK` or `INCONCLUSIVE`; BLOCK wins over missing evidence, PASS requires full gates. |
