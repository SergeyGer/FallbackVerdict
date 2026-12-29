from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts.check_sensitive import sensitive_files

ROOT = Path(__file__).resolve().parents[1]


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=True,
    )
    return completed.stdout.strip()


def _repo(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.invalid")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    (repo / "config").mkdir()
    (repo / "config" / "routes.yaml").write_text("active_policy: R0\n", encoding="utf-8")
    (repo / "eval").mkdir()
    (repo / "eval" / "rules.py").write_text("RULE = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "README.md").write_text("changed docs\n", encoding="utf-8")
    (repo / "config" / "routes.yaml").write_text("active_policy: R1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "docs and policy")
    docs_head = _git(repo, "rev-parse", "HEAD")
    (repo / "eval" / "rules.py").write_text("RULE = 2\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "evaluator change")
    sensitive_head = _git(repo, "rev-parse", "HEAD")
    return repo, base, docs_head + "\n" + sensitive_head


def _run(repo: Path, base: str, head: str, labels: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "check_sensitive.py"),
            "--base-root",
            str(repo),
            "--base-ref",
            base,
            "--head-ref",
            head,
            "--labels",
            labels,
        ],
        text=True,
        capture_output=True,
        check=False,
    )


def test_sensitive_path_classification() -> None:
    assert sensitive_files(["README.md", "config/routes.yaml", "frontend/src/App.tsx"]) == []
    assert sensitive_files(["eval/rules.py", "config/routes.yaml"]) == ["eval/rules.py"]
    assert sensitive_files(["tests/test_x.py", "scripts/trusted_compare.py"]) == [
        "scripts/trusted_compare.py",
        "tests/test_x.py",
    ]
    assert sensitive_files(["backend/fallback_verdict/api.py", ".github/workflows/trusted.yml"]) == [
        ".github/workflows/trusted.yml",
        "backend/fallback_verdict/api.py",
    ]


def test_policy_and_docs_change_does_not_require_label(tmp_path: Path) -> None:
    repo, base, heads = _repo(tmp_path)
    docs_head, _sensitive_head = heads.splitlines()
    completed = _run(repo, base, docs_head)
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_sensitive_change_requires_label_and_label_satisfies_it(tmp_path: Path) -> None:
    repo, base, heads = _repo(tmp_path)
    _docs_head, sensitive_head = heads.splitlines()
    blocked = _run(repo, base, sensitive_head)
    assert blocked.returncode == 1
    assert "eval/rules.py" in blocked.stdout
    assert "sensitive-reviewed" in blocked.stderr
    accepted = _run(repo, base, sensitive_head, labels="dependencies, sensitive-reviewed")
    assert accepted.returncode == 0
    assert "owner review attestation accepted" in accepted.stdout


def test_unreadable_ref_fails_closed(tmp_path: Path) -> None:
    repo, base, _heads = _repo(tmp_path)
    completed = _run(repo, "f" * 40, base)
    assert completed.returncode == 3
    assert "cannot resolve refs" in completed.stderr
