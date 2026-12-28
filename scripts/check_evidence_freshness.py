#!/usr/bin/env python3
"""Fail CI when prompts, models or policy snapshots drift from frozen captures."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fallback_verdict.policy import PolicyRegistry
from fallback_verdict_eval.ci import check_evidence_freshness
from fallback_verdict_eval.evidence import load_bundle

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        registry = PolicyRegistry(ROOT / "config" / "routes.yaml")
        bundle = load_bundle(ROOT / "examples" / "four-cases")
    except Exception as exc:
        print(f"Evidence freshness check failed to load inputs: {exc}", file=sys.stderr)
        return 3
    result = check_evidence_freshness(registry, bundle)
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    if not result["ok"]:
        print("::error::Frozen evidence is stale. Recapture and review before merging.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
