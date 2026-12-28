#!/usr/bin/env python3
"""Promotion guard for the required Compare check.

The protected base revision supplies the incumbent active_policy. If a pull
request changes active_policy, the candidate must earn a full PASS verdict from
the frozen evidence bundle; a BLOCK or INCONCLUSIVE result fails this check.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict_eval.ci import check_policy_promotion
from fallback_verdict_eval.evidence import load_bundle

ROOT = Path(__file__).resolve().parents[1]


def _base_active(ref: str) -> str | None:
    if not ref or set(ref) == {"0"}:
        return None
    try:
        completed = subprocess.run(
            ["git", "show", f"{ref}:config/routes.yaml"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    try:
        data = yaml.safe_load(completed.stdout)
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("active_policy"), str):
        return None
    return data["active_policy"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", default="", help="Protected base commit SHA (empty for initial history).")
    parser.add_argument("--report", help="Optional Compare report JSON to include in the result.")
    args = parser.parse_args()
    try:
        registry = PolicyRegistry(ROOT / "config" / "routes.yaml")
        bundle = load_bundle(ROOT / "examples" / "four-cases")
    except Exception as exc:
        print(f"Promotion check failed to load inputs: {exc}", file=sys.stderr)
        return 3
    base_active = _base_active(args.base_ref)
    result = check_policy_promotion(registry, bundle, base_active_policy=base_active)
    if args.report and Path(args.report).is_file():
        result["compare_report_reasons"] = json.loads(Path(args.report).read_text(encoding="utf-8")).get("reasons", [])
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    if not result["ok"]:
        print(
            "::error::Active policy promotion is blocked by the frozen comparison. "
            "Attach full acceptance evidence and re-run, or revert active_policy.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
