"""FallbackVerdict command line interface.

Exit codes for replay/comparison commands:
  0  PASS
  1  BLOCK
  2  INCONCLUSIVE
  3  invalid evidence or execution error
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import traceback
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from fallback_verdict import __version__ as VERSION
from fallback_verdict.policy import ConfigError

from fallback_verdict_eval.evidence import EvidenceError, load_bundle
from fallback_verdict_eval.explain import explain_case
from fallback_verdict_eval.regression import export_regression
from fallback_verdict_eval.replay import (
    ReplayError,
    compare_bundle,
    parse_override_value,
    verify_expected_report,
)
from fallback_verdict_eval.studio import EXPORT_VERSION, build_studio_data

EXIT_PASS = 0
EXIT_BLOCK = 1
EXIT_INCONCLUSIVE = 2
EXIT_INVALID = 3
VERDICT_EXIT = {"PASS": EXIT_PASS, "BLOCK": EXIT_BLOCK, "INCONCLUSIVE": EXIT_INCONCLUSIVE}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # noqa: D401 - argparse override
        self.print_usage(sys.stderr)
        self.exit(EXIT_INVALID, f"{self.prog}: error: {message}\n")


def _json_dump(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True)


def _parse_overrides(items: list[str] | None) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for item in items or []:
        if "=" not in item:
            raise ReplayError(f"override {item!r} must have the form KEY=VALUE")
        key, raw = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ReplayError(f"override {item!r} has no key")
        overrides[key] = parse_override_value(key, raw)
    return overrides


def _outcome_mark(outcome: str) -> str:
    return {"useful": "useful", "wrong": "wrong", "abstain": "abstain"}.get(outcome, outcome)


def _render_replay(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"FallbackVerdict | {report.get('title', report['bundle_id'])}")
    lines.append(f"Evidence: {report['evidence_type']} · {report['evidence_label']}")
    lines.append(f"Policies: {report['base_policy']} (baseline) vs {report['candidate_policy']} (candidate)")
    lines.append("")
    if report.get("missing"):
        lines.append("Missing evidence: " + ", ".join(report["missing"]))
        lines.append("")
    else:
        base_id, candidate_id = report["base_policy"], report["candidate_policy"]
        base = report[base_id]
        candidate = report[candidate_id]
        lines.append("Changed policy fields")
        if report["policy_diff"]:
            for change in report["policy_diff"]:
                lines.append(f"  {change['field']}: {change['base']!r} -> {change['candidate']!r}")
        else:
            lines.append("  (none)")
        lines.append("")
        lines.append(f"Case      Task              Crit  {base_id} outcome  {candidate_id} outcome  {base_id} cost  {candidate_id} cost  served by")
        lines.append("-" * 104)
        for case_id in report[base_id]["cases"]:
            b = base["cases"][case_id]
            c = candidate["cases"][case_id]
            critical = "yes" if c["critical"] else "no"
            served = f"{c['served_by'] or '-'}"
            lines.append(
                f"{case_id:<10}{b['task']:<18}{critical:<6}{_outcome_mark(b['outcome']):<14}"
                f"{_outcome_mark(c['outcome']):<14}{b['cost_microusd']:>8}  {c['cost_microusd']:>8}  {served}"
            )
        lines.append("")
        lines.append(
            f"{base_id}: {base['useful']}/{base['total']} useful, {base['wrong']} wrong, "
            f"{base['abstain']} abstained, cost {base['cost_microusd']} µ$, "
            f"cost/useful {base['cost_per_useful_microusd']}, fallback calls {base['fallback_calls']}"
        )
        lines.append(
            f"{candidate_id}: {candidate['useful']}/{candidate['total']} useful, {candidate['wrong']} wrong, "
            f"{candidate['abstain']} abstained, cost {candidate['cost_microusd']} µ$, "
            f"cost/useful {candidate['cost_per_useful_microusd']}, fallback calls {candidate['fallback_calls']}"
        )
        lines.append("")
        lines.append("gains: " + (", ".join(report["gains"]) or "none"))
        lines.append("losses: " + (", ".join(report["losses"]) or "none"))
        lines.append("newly wrong: " + (", ".join(report["newly_wrong"]) or "none"))
    lines.append("")
    lines.append(f"VERDICT: {report['verdict']}")
    if report.get("reasons"):
        lines.append("Reasons: " + ", ".join(report["reasons"]))
    if report.get("incomplete_reasons"):
        lines.append("Incomplete: " + ", ".join(report["incomplete_reasons"]))
    if report["verdict"] == "BLOCK":
        lines.append("The candidate is blocked. A reproducible negative result is a valid outcome.")
    elif report["verdict"] == "INCONCLUSIVE":
        lines.append("Evidence is insufficient to promote or reject the candidate.")
    return "\n".join(lines)


def _render_explain(data: dict[str, Any]) -> str:
    lines: list[str] = []
    title = data["title"]
    if not title.startswith(data["case_id"]):
        title = f"{data['case_id']} — {title}"
    lines.append(title)
    lines.append(f"Evidence: {data['evidence_type']} · {data['evidence_label']}")
    lines.append(f"Task: {data['task']}")
    lines.append("")
    lines.append("Source")
    for line in data["source"]["lines"]:
        lines.append(f"  {line['id']} {line['text']}")
    lines.append("")
    lines.append("Independent label")
    label = data["label"]
    lines.append(f"  expected action: {label['expected_action']}")
    lines.append(f"  intended field: {label['intended_field']}")
    lines.append(f"  acceptable value: {label['acceptable_value']}" + (f" {label['currency']}" if label.get("currency") else ""))
    for pair in label["line_pairs"]:
        lines.append(f"  accepted evidence: {pair['evidence_id']} — {pair.get('value', '')} ({pair.get('role', '')})")
    lines.append(f"  severity: {label['severity']} · critical: {str(label['critical']).lower()}")
    if label.get("rationale"):
        lines.append(f"  rationale: {label['rationale']}")
    lines.append("")
    lines.append("Captured responses — runtime check vs independent label")
    base_policy = data["policy_order"][0]
    captured = data["policies"][base_policy]["captured"]
    for lane in ("P", "F"):
        entry = captured.get(lane)
        if not entry:
            lines.append(f"  {lane}: (missing)")
            continue
        raw = entry.get("raw_output")
        raw_text = raw if raw is not None else "(no complete content)"
        lines.append(
            f"  {lane}: {raw_text}  | runtime={entry.get('check')} | independent={entry.get('outcome')}"
        )
    lines.append("")
    lines.append("Routes")
    for policy_id in data["policy_order"]:
        policy = data["policies"][policy_id]
        attempt_summary = " -> ".join(
            f"{a['lane']}:{a['check']} (cost {a['cost_microusd']} µ$)" for a in policy["attempts"]
        )
        lines.append(
            f"  {policy_id}: {policy['outcome']}, served_by={policy['served_by']}, "
            f"route={policy['route_reason']}, terminal={policy['terminal']}, cost={policy['cost_microusd']} µ$"
        )
        if attempt_summary:
            lines.append(f"      attempts: {attempt_summary}")
    lines.append("")
    lines.append("Why this case matters")
    for item in data["why"]:
        lines.append(f"  - {item}")
    lines.append("")
    lines.append(f"Bundle verdict: {data['verdict']}")
    if data.get("reasons"):
        lines.append("Reasons: " + ", ".join(data["reasons"]))
    if data.get("incomplete_reasons"):
        lines.append("Incomplete: " + ", ".join(data["incomplete_reasons"]))
    lines.append("")
    lines.append("Reproduce")
    for command in data["commands"].values():
        lines.append(f"  {command}")
    return "\n".join(lines)


def _load(bundle_path: str):
    return load_bundle(Path(bundle_path))


def cmd_replay(args: argparse.Namespace) -> int:
    bundle = _load(args.bundle)
    report = compare_bundle(
        bundle,
        base_policy=args.base,
        candidate_policy=args.candidate,
        base_overrides=_parse_overrides(args.base_override),
        candidate_overrides=_parse_overrides(args.candidate_override),
    )
    if args.json:
        print(_json_dump(report))
    else:
        print(_render_replay(report))
    return VERDICT_EXIT.get(report["verdict"], EXIT_INVALID)


def cmd_verify(args: argparse.Namespace) -> int:
    bundle = _load(args.bundle)
    report = compare_bundle(bundle)
    verify_expected_report(bundle, report)
    if args.json:
        print(
            _json_dump(
                {
                    "verified": True,
                    "bundle_id": bundle.manifest["bundle_id"],
                    "verdict": report["verdict"],
                    "reasons": report["reasons"],
                    "incomplete_reasons": report.get("incomplete_reasons", []),
                    "checksums": "ok",
                    "checksummed_files": sorted(bundle.checksums),
                    "expected_report": "reproduced",
                }
            )
        )
    else:
        print(f"Verified bundle {bundle.manifest['bundle_id']}: checksums OK")
        print(f"Expected report reproduced: {report['verdict']}" + (f" — {', '.join(report['reasons'])}" if report["reasons"] else ""))
        if report.get("incomplete_reasons"):
            print("Incomplete: " + ", ".join(report["incomplete_reasons"]))
        print("This verification is distinct from replay's policy exit code (0 for a faithful reproduction).")
    return EXIT_PASS


def cmd_explain(args: argparse.Namespace) -> int:
    bundle = _load(args.bundle)
    data = explain_case(bundle, args.case, base_policy=args.base, candidate_policy=args.candidate, bundle_display=args.bundle)
    if args.json:
        print(_json_dump(data))
    else:
        print(_render_explain(data))
    return EXIT_PASS


def cmd_export_test(args: argparse.Namespace) -> int:
    bundle = _load(args.bundle)
    paths = export_regression(
        bundle,
        args.case,
        args.out,
        base_policy=args.base,
        candidate_policy=args.candidate,
    )
    print(f"Exported regression {args.case}:")
    for kind, path in paths.items():
        try:
            shown = path.relative_to(Path.cwd())
        except ValueError:
            shown = path
        print(f"  {kind:<7} {shown}")
    target = Path(args.out) / args.case
    base_id = args.base or bundle.base_policy
    candidate_id = args.candidate or bundle.candidate_policy
    print("")
    print("Expected failure on the risky candidate and pass on the baseline:")
    print(f"  python -m pytest {target}/test_{args.case}.py -k {base_id}")
    print(f"  python -m pytest {target}/test_{args.case}.py -k {candidate_id}")
    return EXIT_PASS


def _settings_from_args(args: argparse.Namespace, *, allow_empty_tokens: bool = False):
    from fallback_verdict.settings import Settings

    supplied = {}
    if getattr(args, "config", None):
        supplied["config_file"] = args.config
    if getattr(args, "data_dir", None):
        supplied["data_dir"] = args.data_dir
    if getattr(args, "host", None):
        supplied["host"] = args.host
    if getattr(args, "port", None):
        supplied["port"] = args.port
    try:
        settings = Settings(**supplied)
    except Exception as exc:
        raise ConfigError(f"invalid settings: {exc}") from exc
    if not allow_empty_tokens and len(settings.auth_registry()) == 0:
        raise ConfigError(
            "no API tokens configured; set FV_API_TOKEN, FV_OPERATOR_TOKEN or FV_API_TOKENS"
        )
    return settings


def cmd_serve(args: argparse.Namespace) -> int:
    import logging

    import uvicorn
    from fallback_verdict.api import create_app

    settings = _settings_from_args(args)
    try:
        app = create_app(settings)
    except Exception as exc:
        raise ConfigError(f"cannot start gateway: {exc}") from exc

    def _reload_handler(signum, frame) -> None:  # pragma: no cover - signal path
        del signum, frame
        try:
            app.state.registry.reload()
        except ConfigError as exc:
            logging.getLogger("fallback_verdict.api").error("SIGHUP reload rejected: %s", exc)

    if hasattr(__import__("signal"), "SIGHUP"):  # pragma: no cover - POSIX only
        import signal

        try:
            signal.signal(signal.SIGHUP, _reload_handler)
        except ValueError:
            pass
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        access_log=True,
        server_header=False,
    )
    return EXIT_PASS


def cmd_worker(args: argparse.Namespace) -> int:
    import asyncio
    import logging

    from fallback_verdict.policy import PolicyRegistry
    from fallback_verdict.store import SQLiteStore
    from fallback_verdict.worker import JsonlFileSink, OutboxWorker

    settings = _settings_from_args(args, allow_empty_tokens=True)
    registry = PolicyRegistry(settings.config_file, active_policy_override=settings.active_policy)
    runtime = registry.runtime_config()
    data_dir = Path(settings.data_dir).resolve()
    store = SQLiteStore(
        data_dir / "fallback-verdict.sqlite3",
        idempotency_ttl_hours=runtime.idempotency_ttl_hours,
        trace_retention_days=runtime.trace_retention_days,
        event_retention_days=runtime.event_retention_days,
    )
    sink = JsonlFileSink(args.export) if args.export else None
    worker = OutboxWorker(store, sink=sink, poll_interval_seconds=settings.outbox_poll_ms / 1000.0)
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    prune = store.prune()
    if prune.get("requests"):
        logging.getLogger("fallback_verdict.worker").info("pruned %s expired trace(s)", prune["requests"])

    async def _run() -> int:
        if args.once:
            delivered = await worker.run_once()
            print(f"Delivered {delivered} outbox event(s).")
            return EXIT_PASS

        async def _prune_loop() -> None:
            while True:
                await asyncio.sleep(3600)
                store.prune()

        prune_task = asyncio.create_task(_prune_loop(), name="fallback-verdict-prune")
        try:
            await worker.run_forever()
        finally:
            prune_task.cancel()
            try:
                await prune_task
            except (asyncio.CancelledError, Exception):
                pass
        return EXIT_PASS

    try:
        return asyncio.run(_run())
    finally:
        store.close()


def cmd_outbox(args: argparse.Namespace) -> int:
    """Operator view of quarantined outbox events and the same-event requeue path."""

    import json

    from fallback_verdict.store import SQLiteStore

    settings = _settings_from_args(args, allow_empty_tokens=True)
    data_dir = Path(settings.data_dir).resolve()
    store = SQLiteStore(data_dir / "fallback-verdict.sqlite3")
    try:
        if args.requeue:
            if not store.requeue_quarantined(args.requeue):
                print(
                    "No quarantined outbox event with that ID; nothing was re-queued.",
                    file=sys.stderr,
                )
                return EXIT_INVALID
            payload = {"requeued": args.requeue, "event_id_preserved": True}
            print(json.dumps(payload, indent=2, sort_keys=True) if args.json else f"Requeued event {args.requeue}.")
            return EXIT_PASS
        events = store.quarantined_outbox(limit=args.limit)
        if args.json:
            print(json.dumps(events, indent=2, ensure_ascii=False, sort_keys=True))
        elif not events:
            print("No quarantined outbox events.")
        else:
            for event in events:
                print(
                    f"{event['event_id']} attempts={event['delivery_attempts']} "
                    f"last_error={event.get('last_error') or 'none'}"
                )
        return EXIT_PASS
    finally:
        store.close()


def cmd_studio_data(args: argparse.Namespace) -> int:
    from fallback_verdict_eval.studio import tree_digest

    bundle = _load(args.bundle)
    out = Path(args.out)
    if args.check:
        with tempfile.TemporaryDirectory(prefix="fv-studio-") as tmp:
            build_studio_data(bundle, Path(tmp), bundle_display=args.bundle)
            expected = tree_digest(tmp)
            actual = tree_digest(out) if out.exists() else {}
            if expected != actual:
                missing = sorted(set(expected) - set(actual))
                extra = sorted(set(actual) - set(expected))
                changed = sorted(name for name in set(expected) & set(actual) if expected[name] != actual[name])
                print(
                    f"Studio data drift in {out}: missing={missing}, extra={extra}, changed={changed}",
                    file=sys.stderr,
                )
                return EXIT_BLOCK
        print(f"Studio data matches {out}.")
        return EXIT_PASS
    build_studio_data(bundle, out, bundle_display=args.bundle)
    print(f"Wrote studio data to {out} (export v{EXPORT_VERSION}).")
    return EXIT_PASS


def cmd_openapi(args: argparse.Namespace) -> int:
    from fallback_verdict.api import create_app
    from fallback_verdict.settings import Settings

    with tempfile.TemporaryDirectory(prefix="fv-openapi-") as tmp:
        settings = Settings(
            config_file=args.config or "config/routes.yaml",
            data_dir=tmp,
            api_token="openapi-export-token-0123456789",
            worker_enabled=False,
        )
        app = create_app(settings, start_worker=False)
        try:
            schema = app.openapi()
        finally:
            # The CLI builds the schema without starting the ASGI lifespan.
            # Close SQLite before TemporaryDirectory removes its files on Windows.
            app.state.store.close()
    rendered = yaml.safe_dump(schema, sort_keys=False, allow_unicode=True)
    out = Path(args.out)
    if args.check:
        current = out.read_text(encoding="utf-8") if out.is_file() else ""
        if current != rendered:
            print(f"OpenAPI drift: {out} does not match the generated schema.", file=sys.stderr)
            return EXIT_BLOCK
        print(f"OpenAPI schema matches {out}.")
        return EXIT_PASS
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8")
    print(f"Wrote {out} ({len(schema.get('paths', {}))} paths).")
    return EXIT_PASS


def cmd_version(args: argparse.Namespace) -> int:
    print(f"FallbackVerdict {VERSION}")
    return EXIT_PASS


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="fv", description="Evaluate LLM fallback policies on paired captures.")
    parser.add_argument("--version", action="version", version=f"FallbackVerdict {VERSION}")
    parser.add_argument("--debug", action="store_true", help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    replay = sub.add_parser("replay", help="Replay base and candidate policies on a bundle and report the verdict.")
    replay.add_argument("--bundle", required=True, help="Path to a versioned evidence bundle.")
    replay.add_argument("--base", help="Baseline policy id (defaults to manifest base_policy).")
    replay.add_argument("--candidate", help="Candidate policy id (defaults to manifest candidate_policy).")
    replay.add_argument("--base-override", action="append", metavar="KEY=VALUE", help="Bounded policy override, e.g. deadline_ms=600.")
    replay.add_argument("--candidate-override", action="append", metavar="KEY=VALUE", help="Bounded candidate override, e.g. escalate_on_multiple_durations=false.")
    replay.add_argument("--json", action="store_true", help="Print the full machine-readable report.")
    replay.set_defaults(func=cmd_replay)

    verify = sub.add_parser("verify", help="Verify checksums and that the expected report is reproduced.")
    verify.add_argument("--bundle", required=True)
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(func=cmd_verify)

    explain = sub.add_parser("explain", help="Explain one case: source, captures, checks, label, routes and reasons.")
    explain.add_argument("--bundle", required=True)
    explain.add_argument("--case", required=True)
    explain.add_argument("--base")
    explain.add_argument("--candidate")
    explain.add_argument("--json", action="store_true")
    explain.set_defaults(func=cmd_explain)

    export = sub.add_parser("export-test", help="Export a case as a self-contained regression test.")
    export.add_argument("--bundle", required=True)
    export.add_argument("--case", required=True)
    export.add_argument("--out", default="regressions", help="Output directory (default: regressions).")
    export.add_argument("--base")
    export.add_argument("--candidate")
    export.set_defaults(func=cmd_export_test)

    serve = sub.add_parser("serve", help="Run the bounded local gateway on the configured host and port.")
    serve.add_argument("--config", help="Routing configuration path (default: config/routes.yaml).")
    serve.add_argument("--data-dir", help="Local data directory (default: var).")
    serve.add_argument("--host", help="Bind host (default: 127.0.0.1).")
    serve.add_argument("--port", type=int, help="Bind port (default: 8080).")
    serve.set_defaults(func=cmd_serve)

    outbox = sub.add_parser("outbox", help="Inspect quarantined outbox events or requeue one by event ID.")
    outbox.add_argument("--config", help="Routing configuration path (default: config/routes.yaml).")
    outbox.add_argument("--data-dir", help="Local data directory (default: var).")
    outbox.add_argument("--requeue", metavar="EVENT_ID", help="Requeue one quarantined event, preserving its event_id.")
    outbox.add_argument("--limit", type=int, default=100, help="Maximum quarantined events to list.")
    outbox.add_argument("--json", action="store_true", help="Print JSON.")
    outbox.set_defaults(func=cmd_outbox)

    worker = sub.add_parser("worker", help="Drain the local outbox (optionally export redacted event JSONL).")
    worker.add_argument("--config", help="Routing configuration path (default: config/routes.yaml).")
    worker.add_argument("--data-dir", help="Local data directory (default: var).")
    worker.add_argument("--export", metavar="PATH", help="Append delivered redacted event metadata as JSONL.")
    worker.add_argument("--once", action="store_true", help="Deliver one bounded batch and exit.")
    worker.set_defaults(func=cmd_worker)

    studio = sub.add_parser("studio-data", help="Generate static Studio data, report and versioned downloads.")
    studio.add_argument("--bundle", default="examples/four-cases", help="Evidence bundle path.")
    studio.add_argument("--out", default="frontend/public/data", help="Output directory below the frontend public root.")
    studio.add_argument("--check", action="store_true", help="Fail when generated files differ from the output directory.")
    studio.set_defaults(func=cmd_studio_data)

    openapi = sub.add_parser("openapi", help="Export or check the committed OpenAPI schema.")
    openapi.add_argument("--config", help="Routing configuration path (default: config/routes.yaml).")
    openapi.add_argument("--out", default="schemas/gateway.openapi.yaml", help="Output schema path.")
    openapi.add_argument("--check", action="store_true", help="Fail when the file differs from the generated schema.")
    openapi.set_defaults(func=cmd_openapi)

    version = sub.add_parser("version", help="Print the installed FallbackVerdict version.")
    version.set_defaults(func=cmd_version)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    debug = bool(getattr(args, "debug", False)) or os.environ.get("FV_DEBUG") == "1"
    try:
        return int(args.func(args))
    except (EvidenceError, ConfigError, ReplayError, OSError) as exc:
        print(f"fv: error: {exc}", file=sys.stderr)
        if debug:
            traceback.print_exc()
        return EXIT_INVALID
    except KeyboardInterrupt:
        print("fv: interrupted", file=sys.stderr)
        return 130
    except Exception as exc:  # pragma: no cover - defensive boundary
        print(f"fv: unexpected error: {exc}", file=sys.stderr)
        if debug:
            traceback.print_exc()
        return EXIT_INVALID


if __name__ == "__main__":
    raise SystemExit(main())
