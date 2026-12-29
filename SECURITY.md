# Security policy

Please report a suspected vulnerability privately through the repository's
**Security → Advisories → Report a vulnerability** flow rather than opening a
public issue. Include the affected commit, reproduction steps, and the smallest
evidence needed to reproduce it.

## Scope

Useful reports include authentication or authorisation bypasses in the gateway,
idempotency or budget bypasses, trace cross-tenant reads, raw provider content
leaking into logs/traces, ways to make an invalid extraction look valid, and
ways to make the protected-base `Compare` or `Sensitive` gate execute candidate
code, accept candidate-controlled evidence, or bypass the `sensitive-reviewed`
attestation.

## Secrets and evidence

- Never commit `.git-token`, `.env`, provider API keys or production captures.
- The bundled examples are synthetic. Do not attach customer data to an issue.
- Revoking a local token is immediate: remove or rotate it in `.env` and restart
  the gateway. Provider keys are held only in environment variables.
- If a token was exposed, revoke it at the issuer and replace it; deleting a
  commit is not sufficient.
- The trusted gate runs from the protected base without secrets or provider
  credentials. Candidate `config/` is data only; report any path where candidate
  code, workflow logic or symlinks could influence evaluation.

See the Wiki **Security, Privacy and Threat Model** page for the full boundary.
