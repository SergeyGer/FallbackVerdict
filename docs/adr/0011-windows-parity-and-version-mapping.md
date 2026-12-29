# ADR 0011 — Windows parity and explicit version mapping

- **Status:** Accepted
- **Date:** 2026-12-29
- **Context:** Preview.1 passed on Linux but failed on Windows in OpenAPI temp
  cleanup, generated file line endings and a test symlink. The release tag also
  did not match the Python package version.
- **Decision:**
  - CI runs Python 3.11 and 3.12 on Windows in addition to Linux; the full suite
    also runs on Linux 3.11. Generated JSON/Studio/regression files use LF.
  - The OpenAPI export closes the SQLite store before temporary cleanup. Test
    prompt fixtures copy instead of symlinking.
  - Version mapping is explicit: Git tag `v1.0.0-preview.2`, Python/`fv`
    `1.0.0b2`, Studio package `1.0.0-preview.2`, Docker image `1.0.0b2`; evidence
    schema `1.0` and Studio export format `1.0.0` stay unchanged.
- **Consequences:** A green Linux run is not sufficient; Windows is a required
  context. Preview tags map to PEP 440-compatible Python versions; stable
  `v1.0.0` is not published while the final acceptance study is outstanding.
