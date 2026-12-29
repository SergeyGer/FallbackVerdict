#!/usr/bin/env python3
"""Require an owner review attestation for trust-sensitive changes.

This check runs from the protected base workflow.  It inspects the PR diff and
event labels; it never checks out or executes candidate code.  The repository is
maintained by a single owner, so the label is an explicit self-attestation and
not an independent second review.  That limitation is documented in the Wiki.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SENSITIVE_PREFIXES = (
    ".github/workflows/",
    ".github/CODEOWNERS",
    "backend/",
    "eval/",
    "examples/",
    "regressions/",
    "schemas/",
    "scripts/",
    "tests/",
)
SENSITIVE_FILES = {"pyproject.toml", "Makefile"}
REVIEW_LABEL = "sensitive-reviewed"


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        text=True,
        capture_output=True,
        check=False,
        timeout=60,
    )


def sensitive_files(files: list[str]) -> list[str]:
    selected = []
    for name in files:
        if name in SENSITIVE_FILES or any(name.startswith(prefix) for prefix in SENSITIVE_PREFIXES):
            selected.append(name)
    return sorted(set(selected))


def changed_files(base_root: Path, base_ref: str, head_ref: str) -> list[str]:
    base = _git(base_root, "rev-parse", f"{base_ref}^{{commit}}")
    head = _git(base_root, "rev-parse", f"{head_ref}^{{commit}}")
    if base.returncode != 0 or head.returncode != 0:
        raise RuntimeError(f"cannot resolve refs {base_ref!r} and {head_ref!r}")
    merge_base = _git(base_root, "merge-base", base.stdout.strip(), head.stdout.strip())
    if merge_base.returncode != 0:
        raise RuntimeError(f"cannot find merge base: {merge_base.stderr.strip()}")
    diff = _git(base_root, "diff", "--name-only", merge_base.stdout.strip(), head.stdout.strip())
    if diff.returncode != 0:
        raise RuntimeError(f"cannot diff candidate: {diff.stderr.strip()}")
    return [line.strip() for line in diff.stdout.splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-root", default=".")
    parser.add_argument("--base-ref", required=True)
    parser.add_argument("--head-ref", required=True)
    parser.add_argument("--labels", default="", help="Comma-separated PR label names from the event.")
    args = parser.parse_args()
    root = Path(args.base_root).resolve()
    labels = {item.strip() for item in args.labels.split(",") if item.strip()}
    try:
        files = changed_files(root, args.base_ref, args.head_ref)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"Sensitive check failed to inspect the PR: {exc}", file=sys.stderr)
        return 3
    sensitive = sensitive_files(files)
    if not sensitive:
        print("No trust-sensitive files changed.")
        return 0
    print("Trust-sensitive files changed:")
    for name in sensitive:
        print(f"  {name}")
    if REVIEW_LABEL in labels:
        print(f"Label {REVIEW_LABEL!r} is present; owner review attestation accepted.")
        return 0
    print(
        f"::error::Trust-sensitive changes require the {REVIEW_LABEL!r} label. "
        "The sole maintainer must review the evaluator, thresholds, evidence, tests or workflow diff "
        "and add the label explicitly. This is a documented self-attestation limitation.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
