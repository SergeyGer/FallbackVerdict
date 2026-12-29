from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _workflows() -> dict[str, dict]:
    loaded = {}
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        loaded[path.name] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def test_secrets_are_ignored_and_never_copied_into_images() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".git-token" in gitignore
    assert ".env" in gitignore
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ".git-token" in dockerignore
    assert ".env" in dockerignore
    assert ".env.*" in dockerignore


def test_all_workflow_actions_are_pinned_to_full_commit_shas() -> None:
    pattern = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.MULTILINE)
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        for ref in pattern.findall(text):
            if ref.startswith("./"):
                continue
            assert re.search(r"@[0-9a-f]{40}$", ref), f"{path.name}: unpinned action {ref}"
            assert "# v" in text.split(ref, 1)[1].splitlines()[0], f"{path.name}: missing version comment for {ref}"


def test_workflows_are_read_only_and_forks_get_no_secrets() -> None:
    for name, workflow in _workflows().items():
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert "secrets." not in text, f"{name} references secrets"
        permissions = workflow.get("permissions", {})
        if isinstance(permissions, dict):
            assert permissions.get("contents") == "read", f"{name} contents permission is not read"
        if name == "trusted.yml":
            assert "pull_request_target:" in text
            assert "workflow_dispatch:" in text
            assert "unshare -n" in text
        else:
            assert "pull_request_target" not in text, name
    assert "pull_request_target" not in (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_required_ci_check_jobs_exist() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for job in ("Validate", "Refresh", "Frontend", "Windows"):
        assert f"name: {job}" in ci
    trusted = (ROOT / ".github" / "workflows" / "trusted.yml").read_text(encoding="utf-8")
    assert "name: Compare" in trusted and "name: Sensitive" in trusted
    codeql = (ROOT / ".github" / "workflows" / "codeql.yml").read_text(encoding="utf-8")
    assert "name: CodeQL" in codeql
    assert "security-events: write" in codeql
    assert "python, javascript-typescript" in codeql


def test_trusted_compare_job_uses_protected_base_and_uploads_on_failure() -> None:
    workflow = _workflows()["trusted.yml"]
    compare = workflow["jobs"]["compare"]
    checkout = next(step for step in compare["steps"] if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha || github.event.inputs.base_ref }}"
    assert checkout["with"]["fetch-depth"] == 0
    assert checkout["with"]["persist-credentials"] is False
    text = (ROOT / ".github" / "workflows" / "trusted.yml").read_text(encoding="utf-8")
    assert "scripts/trusted_compare.py" in text
    assert "unshare -n" in text
    upload = next(step for step in compare["steps"] if str(step.get("uses", "")).startswith("actions/upload-artifact@"))
    assert upload["if"] == "always()"
    assert "reports/compare-report.json" in upload["with"]["path"]
    assert "reports/promotion-report.json" in upload["with"]["path"]
    assert "reports/promotion-result.json" in upload["with"]["path"]


def test_sensitive_job_uses_protected_base_and_event_labels() -> None:
    workflow = _workflows()["trusted.yml"]
    sensitive = workflow["jobs"]["sensitive"]
    checkout = next(step for step in sensitive["steps"] if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha || github.event.inputs.base_ref }}"
    text = (ROOT / ".github" / "workflows" / "trusted.yml").read_text(encoding="utf-8")
    assert "scripts/check_sensitive.py" in text
    assert "sensitive-reviewed" in (ROOT / "scripts" / "check_sensitive.py").read_text(encoding="utf-8")
    assert "pull_request.labels" in text


def test_compose_services_never_auto_restart_and_ollama_is_opt_in() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert set(compose["services"]) == {"gateway", "worker", "ollama"}
    for name, service in compose["services"].items():
        assert service["restart"] == "no", f"{name} has restart policy {service['restart']!r}"
    assert compose["services"]["ollama"]["profiles"] == ["local-models"]
    assert compose["services"]["gateway"]["ports"] == ["127.0.0.1:${FV_GATEWAY_PORT:-8080}:8080"]


def test_systemd_unit_has_no_boot_target_and_no_restart() -> None:
    unit = (ROOT / "deploy" / "systemd" / "fallback-verdict.service").read_text(encoding="utf-8")
    assert not any(line.strip() == "[Install]" for line in unit.splitlines())
    assert "WantedBy=" not in unit
    assert "Restart=no" in unit


def test_readme_image_asset_exists(root: Path) -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/assets/studio-home.png" in readme
    assert (ROOT / "docs" / "assets" / "studio-home.png").is_file()


def test_license_is_present_and_apache_two_zero(root: Path) -> None:
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in text
    assert "Version 2.0" in text
