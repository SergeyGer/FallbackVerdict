# Cost model

All foreground costs are integer **microdollars (µ$)**. A microdollar is one
millionth of a US dollar. Integer arithmetic avoids floating-point drift when
reserving budget or comparing policies; costs are labelled as simulated or real
by `pricing.unit` and `pricing.revision`.

## Price card

Each provider snapshot carries a price card:

| Field | Meaning |
| --- | --- |
| `unit` | `simulated_microusd` for authored fixtures, `microusd` for real paid APIs |
| `revision` | Version of the price card recorded with every attempt |
| `fixed_microusd` | Fixed charge per dispatched call |
| `input_microusd_per_million` | Input token rate per million tokens |
| `output_microusd_per_million` | Output token rate per million tokens |

Upper bound before dispatch (rounding each token component up):

```text
reserve = fixed + ceil(max_input_tokens × input_rate / 1,000,000)
               + ceil(max_output_tokens × output_rate / 1,000,000)
```

Actual settlement uses observed usage when available. When a token rate is
non-zero and usage is unavailable, the reservation is retained (`unknown`), not
released; no savings claim is made while cost is unresolved. A timeout never
implies a free call. A failed attempt is reserved and, for fixed-price fixture
or zero-rate local providers, settled like a successful call.

## Budgets

- Request budget: sum of committed and reserved costs for one trace.
- Daily budget (UTC day): sum across all traces in the store.
- External budget: per-request cap for providers with `destination: remote`;
  local/simulated providers are not counted.
- Reservations are atomic (`BEGIN IMMEDIATE`). Two requests cannot both consume
  the last slot.
- Missing bounds or missing prices fail configuration validation for paid
  remote providers, so an unbounded output cannot be dispatched.

## Four-case fixture

`examples/four-cases` fixes P at **100 µ$** and F at **400 µ$**, simulated.

| Case | R0 cost | R1 cost |
| --- | ---: | ---: |
| I017 | 500 | 500 |
| C014 | 100 | 500 |
| C021 | 100 | 500 |
| I044 | 500 | 500 |
| **Total** | **1,200** | **2,000** |
| Useful answers | 2 | 2 |
| Cost per useful answer | 600 | 1,000 |

The candidate raises cost per useful answer by 66.7%, which exceeds the 10%
efficiency limit. The critical C014 regression blocks promotion even when the
cost check is disabled.

## Local CPU and cloud

Local Ollama pricing is zero in the gateway (`local-cpu-v1`), but CPU seconds
are an operating cost. A live CPU study must report process CPU seconds per
useful answer separately from simulated or paid microdollars. Shadow, judge and
benchmark collection are accounted separately and never borrow foreground
budget. The promotion efficiency gate uses live CPU per useful answer
(≤ 110% of R0), not the fixture's µ$ cost.

The preview.2 development smoke pilot measured gateway plus Ollama process CPU
on a 12-vCPU host, with a complete capture matrix and a 15-case live subset. It is
BLOCK on a safety control and is not acceptance evidence. The final 120-case CPU
study is **NOT RUN**; see [Release evidence](release-evidence.md) and
[CPU study methodology](cpu-study-methodology.md).
