# Evidence bundle and CLI

## Bundle layout

`examples/four-cases` is an immutable, versioned evidence bundle:

| File | Contents |
| --- | --- |
| `manifest.json` | Schema/harness versions, evidence type, provenance, case order, base/candidate policy, price card, timing inputs, expected verdict/reasons/missing, promotion-evidence flag |
| `sources.json` | Synthetic source blocks with task and evidence type |
| `captures.json` | Raw P/F captures per case: HTTP status, content, service time, finish reason, model; no labels or severity |
| `labels.json` | Independent authoring labels: expected action, field, acceptable value, accepted line pairs, severity, criticality, rationale |
| `policies.json` | Self-contained R0/R1 snapshots: policy fields, referenced providers, prompt digests and snapshot digest |
| `expected_report.json` | Deterministic report produced by the CLI |
| `checksums.sha256` | SHA-256 for every payload file |
| `README.md` | Human provenance and reproduction notes (not part of payload checksums) |

All JSON is UTF-8. Checksums cover the six JSON payload files. `verify` rejects
missing files, checksum mismatches, malformed JSON, duplicate keys, non-finite
numbers, invalid labels and inconsistent price cards.

### Manifest and timing inputs

The four-case fixture uses:

- evidence type: `authored_fixture`
- price card: P 100 µ$, F 400 µ$ per dispatched attempt, simulated
- timing: fixed gateway overhead 4 ms, validation 1 ms per attempt, recorded
  P service 40 ms, F service 65 ms
- expected verdict `BLOCK`; reasons `CRITICAL_WRONG/C014`,
  `COST_INCREASE_OVER_10_PERCENT`
- promotion evidence: false

Service times and prices are authored fixture values. They model an offline
clock, not measured latency or spend.

### Canonical report

The report contains:

- metadata: bundle, evidence type/label, harness/spec version, base/candidate,
  policy digests, price card, timing, promotion flag
- verdict, blocking `reasons`, `incomplete_reasons`, gains, losses, newly wrong,
  critical wrong, missing evidence, policy diff
- one aggregate object per policy ID (R0/R1) with useful/wrong/abstain counts,
  coverage, cost, cost per useful, fallback calls/reasons, latency, per-task
  counts, gross rescues, harmful replacements, preventable abstentions, safety
  controls and per-case results
- per-case results: outcome, served-by, answer, terminal/reason, attempts,
  captured P/F details (runtime check vs independent outcome), cost, elapsed,
  deadline, critical/severity, and a short source digest

`expected_report.json` is recomputed from the bundle and compared exactly.
Expected-report contents exclude wall-clock run IDs so the comparison digest is
stable across machines.

## CLI

After installing (`pip install -e ".[dev]"` or `./scripts/bootstrap-dev.sh`):

| Command | Purpose |
| --- | --- |
| `fv replay --bundle examples/four-cases` | Replay baseline/candidate; exit 0 PASS, 1 BLOCK, 2 INCONCLUSIVE, 3 invalid evidence/execution |
| `fv verify --bundle examples/four-cases` | Check payload checksums and that the expected report is reproduced; exit 0 for a faithful BLOCK; 3 on failure |
| `fv explain --bundle examples/four-cases --case C014` | Source, label, both captured answers, runtime checks, routes and why the case matters |
| `fv export-test --bundle ... --case C014 --out regressions` | Generate self-contained fixture, pytest module and README |
| `fv openapi [--check]` | Generate or check `schemas/gateway.openapi.yaml` |
| `fv studio-data [--check]` | Generate deterministic static Studio data and exports under `frontend/public/data` |
| `fv serve` | Run the gateway with env-configured tokens and config |
| `fv worker [--once] [--export PATH]` | Drain/export the outbox |
| `fv version` | Print the installed version |

### Overrides

`--base-override` / `--candidate-override KEY=VALUE` accepts a bounded set:
`escalate_on_multiple_durations`, `max_attempts`, `deadline_ms`,
`request_budget_microusd`, `daily_budget_microusd`. The Studio's scenarios use
the same engine with these overrides.

```bash
# Control: candidate R1 with its only change disabled restores C014, loses C021
fv replay --bundle examples/four-cases \\
  --candidate-override escalate_on_multiple_durations=false
# verdict INCONCLUSIVE (no violation, no promotion evidence), exit 2
```

Exit code 1 from `replay` is the policy result. `verify` deliberately uses
exit 0 to distinguish a faithfully reproduced expected BLOCK from a policy
recommendation. CI asserts both.

### Explain output

`fv explain` shows the decisive disagreement directly:

```text
C014 — two supported values with different meanings
Source
  L1 Invoices are payable within 30 days.
  L2 Either party may terminate with 60 days’ notice.
Independent label
  acceptable value: 30; accepted evidence L1; severity critical
Captured responses — runtime check vs independent label
  P: {"days":30,"evidence_id":"L1"} | runtime=PASS | independent=useful
  F: {"days":60,"evidence_id":"L2"} | runtime=PASS | independent=wrong
Routes
  R0: useful, served_by=P, PRIMARY_ACCEPTED, cost 100 µ$
  R1: wrong, served_by=F, FALLBACK_ACCEPTED, cost 500 µ$
```

It also prints the exact replay/explain/export commands.

### Regression export

`fv export-test` creates `<out>/C014/` (or a versioned copy in the Studio):

- `case.json` — source, both raw captures, independent label, expected allowed
  action, policy predicate, policy snapshots, price/timing and observed verdict
- `test_C014.py` — a generated pytest module parametrised over R0 and R1
- `README.md` — evidence type and commands

For C014 the test asserts a `useful` outcome for both policies. It passes for R0
and fails for R1 with:

```text
C014 regression under policy R1: expected 'useful', got 'wrong'
(served_by='F', route='FALLBACK_ACCEPTED', answer={'days': 60, 'evidence_id': 'L2'})
```

The generated file is intentionally outside default pytest discovery so the
repository's suite stays green while the known failing candidate remains
blocked. Running it explicitly with `-k R0` passes; `-k R1` fails. A fix to the
candidate rule keeps the test and makes both run.

### Studio data

`fv studio-data --out frontend/public/data` writes deterministic `studio.json`,
versioned report exports, compact case files, the C014 regression export and
manifest hashes. It uses the same `compare_bundle` engine as `fv replay`; the
static site performs no inference. CI/Pages compare regenerated data to the
committed files.

## Integrity model

- Checksums detect accidental or unreviewed edits to any payload file.
- Recomputing the report and comparing to `expected_report.json` detects a
  tampered expected outcome even if checksums were regenerated.
- Manifest expected verdict/reasons/missing are checked against the recomputed
  report.
- Bundle policy snapshots must match the current config; the Refresh check fails
  on prompt/model/policy drift.
- A bundle is not a signature. For public promotion, reviewers should also trust
  the pinned repository revision and CI logs; a fully malicious rewrite of both
  code and evidence is a repository review problem, not a checksum problem.
