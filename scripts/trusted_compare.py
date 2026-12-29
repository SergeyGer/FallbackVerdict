#!/usr/bin/env python3
"""Trusted Compare job: protected-base control and policy promotion decision.

Run this from the protected base checkout.  The candidate contributes only its
configuration and prompt data, extracted from its commit; no candidate code is
executed.  The script writes machine-readable reports even when a policy is
blocked or the inputs are invalid.
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

from fallback_verdict_eval.promotion import (
    PromotionError,
    evaluate_promotion,
    is_initial_ref,
    select_bundle,
    verify_base_revision,
    verify_control,
)

GIT_TIMEOUT_SECONDS = 60


def _git(base_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(base_root), *args],
        text=True,
        capture_output=True,
        check=False,
        timeout=GIT_TIMEOUT_SECONDS,
    )


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _extract_candidate_config(base_root: Path, candidate_ref: str, target: Path) -> None:
    resolved = _git(base_root, "cat-file", "-e", f"{candidate_ref}^{{commit}}")
    if resolved.returncode != 0:
        raise PromotionError(
            "CANDIDATE_REVISION_UNREADABLE",
            f"Cannot read candidate revision {candidate_ref!r}: {resolved.stderr.strip()}",
        )
    # git archive is binary data. Keep it bytes: decoding it as text corrupts the
    # tar stream before tarfile sees it.
    archived = subprocess.run(
        ["git", "-C", str(base_root), "archive", candidate_ref, "config"],
        capture_output=True,
        check=False,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if archived.returncode != 0:
        detail = archived.stderr.decode("utf-8", errors="replace").strip()
        raise PromotionError("CANDIDATE_CONFIG_UNAVAILABLE", f"Cannot archive candidate config: {detail}")
    with tarfile.open(fileobj=io.BytesIO(archived.stdout), mode="r:") as archive:
        members = archive.getmembers()
        for member in members:
            name = Path(member.name)
            if member.name.startswith("/") or ".." in name.parts or not (member.isfile() or member.isdir()):
                raise PromotionError("CANDIDATE_ARCHIVE_UNSAFE", f"Unsafe candidate config entry: {member.name!r}")
            if not (member.name == "config" or member.name.startswith("config/")):
                raise PromotionError("CANDIDATE_ARCHIVE_UNSAFE", f"Candidate archive contains non-config path: {member.name!r}")
        for member in members:
            archive.extract(member, target)
    if not (target / "config" / "routes.yaml").is_file():
        raise PromotionError("CANDIDATE_CONFIG_MISSING", "Candidate tree does not contain config/routes.yaml")


def _error_result(*, base_ref: str, candidate_ref: str, error: PromotionError) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "ok": False,
        "promotion_required": None,
        "base_ref": base_ref or None,
        "candidate_ref": candidate_ref or None,
        "error": {"code": error.code, "message": error.message},
        "verdict": None,
        "reasons": [],
        "incomplete_reasons": [],
        "changed_case_ids": [],
    }


def _summary(control_verdict: str | None, result: dict[str, Any]) -> str:
    lines = ["## Trusted Compare", ""]
    if control_verdict is not None:
        lines.append(f"- Protected four-case control: **{control_verdict}** (expected BLOCK)")
    if result.get("ok"):
        if result.get("promotion_required"):
            lines.append(f"- Promotion: **PASS** for {result.get('base_active_policy')} -> {result.get('candidate_active_policy')}")
        else:
            lines.append("- Promotion: not required; active policy content is unchanged")
    else:
        lines.append(
            f"- Promotion: **BLOCK**; reasons: {', '.join(result.get('reasons', [])) or result.get('error', {}).get('code', 'unknown')}"
        )
        if result.get("changed_case_ids"):
            lines.append(f"- Changed case IDs: {', '.join(result['changed_case_ids'])}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-root", default=".", help="Protected base checkout root.")
    parser.add_argument("--base-ref", default="", help="Protected base commit SHA (empty for initial history).")
    parser.add_argument("--candidate-ref", default="", help="Candidate commit SHA or PR ref.")
    parser.add_argument("--candidate-config-dir", help="Already-extracted candidate tree (local tests only).")
    parser.add_argument("--bundle", default=None, help="Protected evidence bundle path within base root.")
    parser.add_argument("--config", default=None, help="Config path within the base/candidate roots.")
    parser.add_argument("--report-dir", default=".", help="Directory for JSON and Markdown reports.")
    args = parser.parse_args()

    base_root = Path(args.base_root).resolve()
    report_dir = Path(args.report_dir).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "ok": False,
        "promotion_required": None,
        "base_ref": args.base_ref or None,
        "candidate_ref": args.candidate_ref or None,
        "verdict": None,
        "reasons": [],
        "incomplete_reasons": [],
        "changed_case_ids": [],
    }
    control_verdict: str | None = None
    try:
        verify_base_revision(base_root, args.base_ref)
        control_report = verify_control(base_root)
        control_verdict = control_report["verdict"]
        _write_json(report_dir / "compare-report.json", control_report)

        if is_initial_ref(args.base_ref):
            result.update(
                {
                    "ok": True,
                    "promotion_required": False,
                    "initial_history": True,
                    "base_bundle": select_bundle(base_root, args.bundle)[0],
                }
            )
            _write_json(report_dir / "promotion-result.json", result)
            (report_dir / "summary.md").write_text(_summary(control_verdict, result), encoding="utf-8", newline="\n")
            print("Protected base has no previous history; promotion gate skipped. Teaching control BLOCK reproduced.")
            return 0

        if not args.candidate_config_dir and not args.candidate_ref:
            raise PromotionError("CANDIDATE_REVISION_REQUIRED", "A candidate commit or config tree is required.")
        with tempfile.TemporaryDirectory(prefix="fallback-verdict-candidate-") as temporary:
            if args.candidate_config_dir:
                candidate_root = Path(args.candidate_config_dir).resolve()
            else:
                candidate_root = Path(temporary)
                _extract_candidate_config(base_root, args.candidate_ref, candidate_root)
            evaluated = evaluate_promotion(
                base_root,
                candidate_root,
                base_ref=args.base_ref,
                candidate_ref=args.candidate_ref,
                bundle_rel=args.bundle,
                config_rel=args.config,
            )
        result = evaluated["promotion"]
        comparison = evaluated["comparison_report"]
        if comparison is not None:
            _write_json(report_dir / "promotion-report.json", comparison)
        _write_json(report_dir / "promotion-result.json", result)
        (report_dir / "summary.md").write_text(_summary(control_verdict, result), encoding="utf-8", newline="\n")
        print(_summary(control_verdict, result))
        if not result["ok"]:
            print(
                "::error::Protected promotion gate blocked. Inspect promotion-result.json and promotion-report.json.",
                file=sys.stderr,
            )
            return 1
        return 0
    except PromotionError as exc:
        result = _error_result(base_ref=args.base_ref, candidate_ref=args.candidate_ref, error=exc)
        _write_json(report_dir / "promotion-result.json", result)
        (report_dir / "summary.md").write_text(_summary(control_verdict, result), encoding="utf-8", newline="\n")
        print(f"::error::{exc.code}: {exc.message}", file=sys.stderr)
        return 3
    except Exception as exc:  # pragma: no cover - defensive trusted boundary
        promotion_error = PromotionError("UNEXPECTED_TRUSTED_ERROR", f"Unexpected trusted comparison error: {exc}")
        result = _error_result(base_ref=args.base_ref, candidate_ref=args.candidate_ref, error=promotion_error)
        _write_json(report_dir / "promotion-result.json", result)
        (report_dir / "summary.md").write_text(_summary(control_verdict, result), encoding="utf-8", newline="\n")
        print(f"::error::{promotion_error.code}: {promotion_error.message}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
