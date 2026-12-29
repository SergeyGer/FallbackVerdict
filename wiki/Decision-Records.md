# Decision records

Architecture decisions are versioned in
[`docs/adr/`](https://github.com/SergeyGer/FallbackVerdict/tree/main/docs/adr).
This page is the index.

| ADR | Decision | Why it matters |
| --- | --- | --- |
| [0001](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0001-independent-scorer-boundary.md) | Keep runtime checks separate from independent scoring | A valid-looking answer can still be wrong; route workers never read gold labels |
| [0002](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0002-frozen-paired-captures.md) | Freeze paired captures and replay offline | Same cells for both policies; reproducible checkout without API keys |
| [0003](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0003-sqlite-outbox-and-unknown-attempts.md) | SQLite WAL, atomic reservations and UNKNOWN attempts | Local durability without exactly-once billing claims |
| [0004](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0004-fail-closed-strict-validation.md) | Fail closed and parse model output strictly | No unchecked bytes, no streaming prefixes, no fallback after explicit stop/outage |
| [0005](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0005-repository-rulesets-and-required-checks.md) | Protect main with Repository Rulesets and required checks | Tests, CodeQL and evidence freshness block merges |
| [0006](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0006-on-demand-services-no-autostart.md) | On-demand services, never boot-enabled | Containers and unit stay down after server reboot until started |
| [0007](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0007-preview-status-separate-from-release-gates.md) | Publish preview status separately from release gates | Four-case BLOCK is reproducible; real model study and cloud remain NOT RUN |
| [0008](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0008-measured-study-evidence-and-missing-cells.md) | Require measured study evidence; preserve violations when cells are missing | Synthetic summaries and zero CPU cannot pass; incomplete data is not a number |
| [0009](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0009-protected-base-trusted-promotion.md) | Protected-base Compare, candidate config as data, sensitive owner attestation | Candidate code cannot edit the evaluator or evidence that gates it |
| [0010](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0010-response-trace-and-outbox-lifecycle.md) | Deadline includes persistence; 24 h bodies; durable outbox with quarantine/requeue | Late commits return 504; traces and events survive request deletion |
| [0011](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0011-windows-parity-and-version-mapping.md) | Windows 3.11/3.12 CI and explicit preview version mapping | Linux-only green was insufficient; tag and package versions must agree |
| [0012](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/adr/0012-preview3-obligation-precheck-metrics-and-sampling.md) | Obligation-aware precheck, decision-only metrics, run provenance and independent acceptance templates | Safety is decided before models; late/unmeasured answers cannot inflate benefit; final sampling is independent at template level |

## Related normative documents

- [Cost model](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/cost-model.md)
- [Data and model licences](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/data-and-model-licences.md)
- [Threat model](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/threat-model.md)
- [Rollback runbook](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/rollback-runbook.md)
- [Release evidence](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/release-evidence.md)
