import json
import os
import subprocess
import sys

import httpx2
import pytest
from mcp import Client

from server.main import build_server
from server.tests.conftest import needs_db

pytestmark = pytest.mark.anyio

TOKEN = "test-token"  # noqa: S105


async def test_tools_are_described():
    async with Client(build_server()) as client:
        listed = {tool.name: tool for tool in (await client.list_tools()).tools}
    assert set(listed) == {"list_tables", "describe_table", "run_query"}
    for tool in listed.values():
        assert tool.description
        assert tool.output_schema
        assert tool.annotations.read_only_hint


@needs_db
async def test_results_and_errors():
    async with Client(build_server()) as client:
        good = await client.call_tool("run_query", {"sql": "SELECT 1 AS one"})
        bad = await client.call_tool("run_query", {"sql": "DROP TABLE orders"})
    assert not good.is_error
    assert good.structured_content == {
        "columns": ["one"],
        "rows": [[1]],
        "row_count": 1,
        "truncated": False,
    }
    assert bad.is_error
    assert json.loads(bad.content[0].text) == {
        "error": "rejected",
        "message": "only SELECT queries are allowed",
    }
    # strict clients check this against the output schema and would hide the error
    assert bad.structured_content is None


async def test_a_crash_shows_no_internals(monkeypatch):
    def crash():
        raise RuntimeError("secret detail")

    monkeypatch.setattr("server.tools.list_tables", crash)
    async with Client(build_server()) as client:
        result = await client.call_tool("list_tables", {})
    assert result.is_error
    assert result.content[0].text == "Error executing tool list_tables"


@pytest.mark.parametrize(
    ("header", "status"),
    [(None, 401), ("Bearer wrong", 401), (f"Basic {TOKEN}", 401), (f"Bearer {TOKEN}", 200)],
)
async def test_http_needs_the_token(header, status):
    server = build_server(TOKEN)
    app = server.streamable_http_app(json_response=True)
    headers = {"Accept": "application/json, text/event-stream"}
    if header:
        headers["Authorization"] = header
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    transport = httpx2.ASGITransport(app=app)
    async with (
        server.session_manager.run(),
        httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client,
    ):
        response = await client.post("/mcp", json=initialize, headers=headers)
    assert response.status_code == status


@pytest.mark.parametrize("token", [None, "", "  "])
def test_http_refuses_to_start_without_a_token(token):
    env = {k: v for k, v in os.environ.items() if k != "MCP_BEARER_TOKEN"}
    env["DATABASE_URL_READONLY"] = "postgresql://unused"
    if token is not None:
        env["MCP_BEARER_TOKEN"] = token
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "server.main", "--http"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 1
    assert "MCP_BEARER_TOKEN is not set" in result.stderr
