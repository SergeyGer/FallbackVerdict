The `v1` label in this directory is historical and wrong. The manifest's
`prompt_sha256` values (`bc194a42...`, `b973cbdc...`) match the current v2 prompts
in `config/prompts/`; these calls therefore measured v2 prompts. The run was
interrupted by the concurrently running development study after four measured
calls; two were useful and two were HTTP timeouts at 22 s. Raw records are
unchanged.
