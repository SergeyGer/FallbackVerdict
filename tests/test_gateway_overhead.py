from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fallback_verdict.contracts import check_output, parse_source, precheck_source

from scripts import run_gateway_overhead as overhead

ROOT = Path(__file__).resolve().parents[1]


def test_overhead_fixture_is_exactly_2048_bytes_and_valid() -> None:
    payload = json.loads((ROOT / "examples/gateway-overhead/sources.json").read_text(encoding="utf-8"))
    source_text = payload[overhead.SOURCE_ID]["text"]
    assert len(source_text.encode("utf-8")) == 2048
    assert payload[overhead.SOURCE_ID]["task"] == "invoice_due_v1"
    source = parse_source("invoice_due_v1", source_text)
    precheck = precheck_source(source)
    assert precheck.proceeds
    check = check_output(source, precheck, '{"amount_minor":9900,"currency":"EUR","evidence_id":"L3"}')
    assert check.valid
    checksums = (ROOT / "examples/gateway-overhead/checksums.sha256").read_text(encoding="utf-8").splitlines()
    covered = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in checksums}
    for name in ("sources.json", "captures.json"):
        assert covered[name] == hashlib.sha256((ROOT / "examples/gateway-overhead" / name).read_bytes()).hexdigest()


def test_overhead_config_is_fixture_only_with_concurrency_eight() -> None:
    import yaml

    config = yaml.safe_load((ROOT / "config/routes.gateway-overhead.yaml").read_text(encoding="utf-8"))
    assert config["active_policy"] == "R0"
    assert config["synthetic_catalogue"] == "../examples/gateway-overhead"
    assert config["gateway"]["queue_limit"] == 8
    providers = config["providers"]
    assert providers["local_p"]["type"] == "fixture"
    assert providers["local_f"]["type"] == "fixture"
    assert providers["local_p"]["max_concurrency"] == 8
    assert providers["local_f"]["max_concurrency"] == 8
    assert providers["local_p"]["fixture_bundle"] == "../examples/gateway-overhead"


def test_nearest_rank_and_summary() -> None:
    values = [float(value) for value in range(1, 101)]
    assert overhead._nearest_rank(values, 50) == 50.0
    assert overhead._nearest_rank(values, 95) == 95.0
    assert overhead._nearest_rank(values, 99) == 99.0
    assert overhead._nearest_rank([], 95) is None
    summary = overhead._summary(values)
    assert summary["n"] == 100 and summary["p95"] == 95.0 and summary["p99"] == 99.0


def test_error_classification() -> None:
    assert overhead._classify(200, {"choices": []}) == (True, "PASS", "ANSWER")
    assert overhead._classify(503, {"error": {"code": "UNAVAILABLE"}}) == (False, "ERROR", "UNAVAILABLE")
    assert overhead._classify(500, None) == (False, "ERROR", "HTTP_500")
