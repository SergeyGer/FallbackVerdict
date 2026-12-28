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

## Related normative documents

- [Cost model](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/cost-model.md)
- [Data and model licences](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/data-and-model-licences.md)
- [Threat model](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/threat-model.md)
- [Rollback runbook](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/rollback-runbook.md)
- [Release evidence](https://github.com/SergeyGer/FallbackVerdict/blob/main/docs/release-evidence.md)
