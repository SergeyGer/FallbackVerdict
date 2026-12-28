from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import yaml
from openai import AsyncOpenAI

from tests.support import OWNER_TOKEN, SOURCE_I017, make_app


def test_committed_openapi_documents_the_supported_subset(root: Path) -> None:
    schema = yaml.safe_load((root / "schemas" / "gateway.openapi.yaml").read_text(encoding="utf-8"))
    assert schema["openapi"].startswith("3.1")
    chat = schema["paths"]["/v1/chat/completions"]["post"]
    assert chat["security"] == [{"BearerAuth": []}]
    params = {param["name"]: param for param in chat["parameters"]}
    assert params["Idempotency-Key"]["required"] is True
    responses = chat["responses"]
    for status in ("200", "400", "401", "403", "409", "413", "422", "429", "503", "504"):
        assert status in responses
    ref = chat["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    request_schema = schema["components"]["schemas"][ref.rsplit("/", 1)[-1]]
    assert request_schema["additionalProperties"] is False
    assert request_schema["properties"]["stream"]["const"] is False
    assert request_schema["properties"]["n"]["const"] == 1
    assert request_schema["properties"]["messages"]["maxItems"] == 1
    message_ref = request_schema["properties"]["messages"]["items"]["$ref"]
    message_schema = schema["components"]["schemas"][message_ref.rsplit("/", 1)[-1]]
    assert message_schema["properties"]["role"]["const"] == "user"
    assert message_schema["additionalProperties"] is False
    assert schema["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
    assert "/health/ready" in schema["paths"]
    assert "/v1/traces/{trace_id}" in schema["paths"]


def test_openapi_cli_check_matches(root: Path) -> None:
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "fallback_verdict_eval", "openapi", "--check"],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "matches" in result.stdout


async def test_pinned_openai_client_uses_the_gateway(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    key = "openai-pinned-key-0123456789"
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http_client:
            client = AsyncOpenAI(
                api_key=OWNER_TOKEN,
                base_url="http://test/v1",
                http_client=http_client,
                max_retries=0,
            )
            response = await client.chat.completions.create(
                model="invoice",
                messages=[{"role": "user", "content": SOURCE_I017}],
                extra_headers={"Idempotency-Key": key},
            )
            assert response.object == "chat.completion"
            assert response.model == "invoice"
            assert response.choices[0].finish_reason == "stop"
            assert json.loads(response.choices[0].message.content) == {
                "amount_minor": 9900,
                "currency": "EUR",
                "evidence_id": "L3",
            }
            replay = await client.chat.completions.create(
                model="invoice",
                messages=[{"role": "user", "content": SOURCE_I017}],
                extra_headers={"Idempotency-Key": key},
            )
            assert replay.id == response.id
            await client.close()


async def test_openai_client_surfaces_typed_errors(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http_client:
            client = AsyncOpenAI(
                api_key=OWNER_TOKEN,
                base_url="http://test/v1",
                http_client=http_client,
                max_retries=0,
            )
            with pytest.raises(Exception) as excinfo:
                await client.chat.completions.create(
                    model="payment_days_v1",
                    messages=[{"role": "user", "content": "L1 Payment is due on receipt."}],
                    extra_headers={"Idempotency-Key": "openai-error-key-0123456789"},
                )
            text = str(excinfo.value)
            assert "ABSTAIN" in text or "abstain" in text.lower()
            await client.close()
