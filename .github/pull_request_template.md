## Summary

<!-- What decision or defect does this change address? -->

## Evidence and policy impact

- [ ] I did not change the active policy in `config/routes.yaml`.
- [ ] If I changed a prompt, model, policy or provider snapshot, I refreshed the frozen evidence and explained the capture provenance.
- [ ] If this PR changes `active_policy`, the Compare check has a full `PASS` verdict (a fixture BLOCK is not evidence for promotion).
- [ ] I did not weaken labels, evaluator checks, tests, workflows or thresholds.

## Verification

- [ ] `fv verify --bundle examples/four-cases`
- [ ] `pytest -q`
- [ ] `ruff check backend eval tests scripts`
- [ ] `cd frontend && npm test && npm run build`
- [ ] `python scripts/check_evidence_freshness.py`

## Notes for reviewers

<!-- Link the changed cases, evidence type, rollback path and any known limitations. -->
