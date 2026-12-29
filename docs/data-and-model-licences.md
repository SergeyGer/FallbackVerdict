# Data and model licence notes

This is an engineering summary, not legal advice. Confirm upstream terms before
redistributing datasets, prompts or model weights.

## Repository and synthetic evidence

- FallbackVerdict source, documentation, synthetic fixtures, prompts and the
  schema/OpenAPI contracts are licensed under **Apache-2.0** (see `LICENSE`).
- `examples/four-cases` contains authored synthetic documents, captures and
  labels. It contains no customer data, no real contract text and no model
  weights.
- `FallbackVerdict_Acceptance_Example.py` is the dependency-free acceptance
  companion supplied with the technical specification; it is distributed under
  the repository licence.
- The four public cases intentionally expose their labels. Treat them as
  teaching data, not a held-out evaluation set.

## Configured local models

`config/routes.ollama.yaml` is an opt-in profile and does not download weights.
The default tags are design choices, not measured or endorsed models:

| Lane | Configured model | Upstream licence note |
| --- | --- | --- |
| Primary | `qwen2.5:3b-instruct` | Qwen2.5 model family; check the upstream model card for the exact tag |
| Fallback | `llama3.2:3b-instruct` | Llama 3.2 Community Licence; additional acceptable-use terms apply |

The preview.2 development smoke pilot used a smaller pair:
`qwen2.5:0.5b-instruct` (P) and `qwen2.5:1.5b-instruct` (F), both Qwen2.5 and
distributed under Apache-2.0; both were run through Ollama with JSON mode. The
study manifest records the exact model names and licences. That pair is tuning
evidence, not the acceptance pair.

Before a real study, pin the model revision/digest returned by the local runtime,
record its licence and acceptance terms, and score the frozen captures. The
repository does not ship or redistribute model weights. The final 120-case
acceptance study is **NOT RUN** in this preview; only the development smoke pilot
is published.

## Remote providers (opt-in only)

Remote adapters (`openai_compatible` for OpenRouter-style endpoints and `gemini`)
are disabled in the default profile. They require an explicit `remote_allowlist`
policy, a configured API key environment variable, a positive external budget
and an exact match in the bundled synthetic catalogue. Provider terms, data
retention and model licences are the adopter's responsibility; only synthetic
bundled inputs may use a remote path.

## Frontend dependencies

The React Studio uses open-source packages pinned in
`frontend/package-lock.json`; their licences are available from each package.
No analytics, remote fonts, CDNs or tracking scripts are loaded at runtime.
