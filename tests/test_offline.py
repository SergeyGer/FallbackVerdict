from __future__ import annotations

import socket


def test_replay_cli_and_engine_open_no_network_socket(monkeypatch, bundle, capsys) -> None:
    from fallback_verdict_eval.cli import main

    def blocked(*args, **kwargs):
        raise AssertionError("offline replay attempted network access")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    code = main(["replay", "--bundle", "examples/four-cases"])
    captured = capsys.readouterr()
    assert code == 1
    assert "VERDICT: BLOCK" in captured.out
    assert "CRITICAL_WRONG/C014" in captured.out
