"""Export a reviewed synthetic incident as a self-contained regression test."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fallback_verdict.policy import ConfigError, PolicySnapshot, snapshot_from_dict

from fallback_verdict_eval.evidence import EvidenceBundle, EvidenceError
from fallback_verdict_eval.replay import ReplayError, compare_bundle, replay_case
from fallback_verdict_eval.scorer import expected_answers

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _fixture_bundle(fixture: dict[str, Any]) -> EvidenceBundle:
    case_id = fixture["case_id"]
    policy_snapshots: dict[str, PolicySnapshot] = {}
    for policy_id, data in fixture["policy_snapshots"].items():
        try:
            policy_snapshots[policy_id] = snapshot_from_dict(data)
        except ConfigError as exc:
            raise EvidenceError(f"invalid policy snapshot {policy_id!r} in fixture: {exc}") from exc
    source = fixture["source"]
    return EvidenceBundle(
        root=Path(__file__).resolve().parent,
        manifest={
            "schema_version": fixture.get("schema_version", "1.0"),
            "bundle_id": f"regression-{case_id}",
            "title": f"Regression fixture {case_id}",
            "evidence_type": fixture["evidence_type"],
            "evidence_label": fixture["evidence_label"],
            "case_order": [case_id],
            "base_policy": fixture["baseline_policy"],
            "candidate_policy": fixture["candidate_policy"],
            "price_card": fixture["price_card"],
            "timing": fixture["timing"],
            "promotion_evidence": False,
            "expected_verdict": fixture.get("expected", {}).get("observed_verdict", "BLOCK"),
        },
        sources={case_id: {"task": source["task"], "text": source["text"], "evidence_type": fixture["evidence_type"]}},
        captures={case_id: fixture["responses"]},
        labels={case_id: fixture["label"]},
        policy_snapshots=policy_snapshots,
        expected_report={},
        checksums={},
    )


def run_case_fixture(fixture_path: str | Path, policy_id: str) -> dict[str, Any]:
    """Replay one self-contained regression fixture under a named policy."""

    path = Path(fixture_path).resolve()
    try:
        fixture = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise EvidenceError(f"cannot read regression fixture {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise EvidenceError(f"invalid regression fixture {path}: {exc}") from exc
    if policy_id not in fixture.get("policy_snapshots", {}):
        raise EvidenceError(f"policy {policy_id!r} is not present in the regression fixture")
    bundle = _fixture_bundle(fixture)
    snapshot = bundle.policy_snapshots[policy_id]
    case_id = fixture["case_id"]
    return replay_case(
        bundle=bundle,
        case_id=case_id,
        snapshot=snapshot,
        timing=fixture["timing"],
    )


def build_case_fixture(
    bundle: EvidenceBundle,
    case_id: str,
    *,
    base_policy: str | None = None,
    candidate_policy: str | None = None,
) -> dict[str, Any]:
    if case_id not in bundle.case_order:
        raise ReplayError(f"case {case_id!r} is not present in bundle {bundle.manifest['bundle_id']!r}")
    base_id = base_policy or bundle.base_policy
    candidate_id = candidate_policy or bundle.candidate_policy
    if base_id not in bundle.policy_snapshots or candidate_id not in bundle.policy_snapshots:
        raise ReplayError("base or candidate policy is not present in the bundle")
    report = compare_bundle(bundle, base_policy=base_id, candidate_policy=candidate_id)
    if report.get("missing"):
        raise ReplayError("cannot export a regression from a bundle with missing evidence")
    base_case = report[base_id]["cases"][case_id]
    candidate_case = report[candidate_id]["cases"][case_id]
    label = bundle.labels[case_id]
    source = bundle.sources[case_id]
    allowed = expected_answers(label)
    if label.get("expected_action") == "extract" and allowed:
        required_outcome = "useful"
    else:
        required_outcome = base_case["outcome"]
    return {
        "schema_version": "1.0",
        "case_id": case_id,
        "title": source.get("title", case_id),
        "evidence_type": bundle.evidence_type,
        "evidence_label": bundle.evidence_label,
        "source": {"task": source["task"], "text": source["text"]},
        "responses": bundle.captures[case_id],
        "label": label,
        "baseline_policy": base_id,
        "candidate_policy": candidate_id,
        "policy_snapshots": {
            base_id: bundle.policy_snapshots[base_id].to_dict(),
            candidate_id: bundle.policy_snapshots[candidate_id].to_dict(),
        },
        "price_card": bundle.manifest["price_card"],
        "timing": bundle.manifest["timing"],
        "expected": {
            "allowed_action": label.get("expected_action"),
            "acceptable_answers": allowed,
            "baseline": {
                "outcome": base_case["outcome"],
                "served_by": base_case["served_by"],
                "terminal": base_case["terminal"],
            },
            "candidate_observed": {
                "outcome": candidate_case["outcome"],
                "served_by": candidate_case["served_by"],
                "terminal": candidate_case["terminal"],
            },
            "required_outcome_for_every_policy": required_outcome,
            "observed_verdict": report["verdict"],
            "observed_reasons": report["reasons"],
        },
        "policy_predicate": {
            "id": "no-harmful-replacement",
            "description": (
                "A routing candidate must not replace a runtime-valid primary answer that the independent "
                "label marks correct with a fallback answer that the independent label marks wrong."
            ),
            "must_hold": f"Every tested policy returns a {required_outcome!r} outcome for {case_id}.",
        },
    }


def render_test_source(case_id: str, fixture: dict[str, Any]) -> str:
    required = fixture["expected"]["required_outcome_for_every_policy"]
    baseline = fixture["baseline_policy"]
    candidate = fixture["candidate_policy"]
    return f'''"""Regression test generated by FallbackVerdict for case {case_id}.

This file is generated data-adjacent test code: do not edit it by hand. It loads
the frozen fixture next to it and replays the same routing predicate for both
the baseline and candidate policies. It fails for a policy that causes the
regression and passes once the rule is fixed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fallback_verdict_eval.regression import run_case_fixture

FIXTURE_PATH = Path(__file__).with_name("case.json")
FIXTURE = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
REQUIRED_OUTCOME = {required!r}


@pytest.mark.parametrize("policy_id", [{baseline!r}, {candidate!r}])
def test_{case_id}_must_not_serve_a_regression(policy_id: str) -> None:
    result = run_case_fixture(FIXTURE_PATH, policy_id)
    assert result["outcome"] == REQUIRED_OUTCOME, (
        f"{{FIXTURE['case_id']}} regression under policy {{policy_id}}: "
        f"expected {{REQUIRED_OUTCOME!r}}, got {{result['outcome']!r}} "
        f"(served_by={{result['served_by']!r}}, route={{result['route_reason']!r}}, "
        f"answer={{result['answer']!r}}). See {{FIXTURE_PATH}} and the evidence type "
        f"{{FIXTURE['evidence_type']!r}}."
    )
'''


def export_regression(
    bundle: EvidenceBundle,
    case_id: str,
    out_dir: str | Path,
    *,
    base_policy: str | None = None,
    candidate_policy: str | None = None,
) -> dict[str, Path]:
    """Write case.json, a generated pytest module and a README under out_dir/case_id."""

    if not _SAFE_ID.fullmatch(case_id):
        raise ReplayError(f"case id {case_id!r} is not safe for a filesystem component")
    fixture = build_case_fixture(
        bundle,
        case_id,
        base_policy=base_policy,
        candidate_policy=candidate_policy,
    )
    target = Path(out_dir).resolve() / case_id
    target.mkdir(parents=True, exist_ok=True)
    case_path = target / "case.json"
    test_path = target / f"test_{case_id}.py"
    readme_path = target / "README.md"
    case_path.write_text(
        json.dumps(fixture, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    test_path.write_text(render_test_source(case_id, fixture), encoding="utf-8", newline="\n")
    required = fixture["expected"]["required_outcome_for_every_policy"]
    readme_path.write_text(
        f"""# Regression fixture {case_id}

- **Evidence type:** `{fixture['evidence_type']}` — {fixture['evidence_label']}
- **Source:** `{fixture['source']['task']}` with {len(fixture['source']['text'].splitlines())} numbered lines
- **Baseline policy:** `{fixture['baseline_policy']}` (snapshot digest `{fixture['policy_snapshots'][fixture['baseline_policy']]['digest']}`)
- **Candidate policy:** `{fixture['candidate_policy']}` (snapshot digest `{fixture['policy_snapshots'][fixture['candidate_policy']]['digest']}`)
- **Required outcome for every policy:** `{required}`
- **Observed candidate outcome:** `{fixture['expected']['candidate_observed']['outcome']}` (served by `{fixture['expected']['candidate_observed']['served_by']}`)
- **Observed verdict on the source bundle:** `{fixture['expected']['observed_verdict']}`

Run from the repository root after installing the package (`pip install -e ".[dev]"`):

```bash
# Baseline must pass
python -m pytest regressions/{case_id}/test_{case_id}.py -k {fixture['baseline_policy']}

# Candidate currently fails (the regression is still present)
python -m pytest regressions/{case_id}/test_{case_id}.py -k {fixture['candidate_policy']}
```

The generated test is intentionally not collected by the default test suite. It
becomes a required regression check when the candidate rule is promoted. The
fixture contains the input, both raw synthetic responses, the independent label,
the policy predicate and the exact policy snapshots. No provider credentials are
used.
""",
        encoding="utf-8",
        newline="\n",
    )
    return {"case": case_path, "test": test_path, "readme": readme_path}
