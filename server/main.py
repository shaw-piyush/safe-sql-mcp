"""MCP server. All the MCP SDK code is in this file.

python -m server.main           stdio, for a local client that starts the server itself
python -m server.main --http    Streamable HTTP with a bearer token
"""

import argparse
import json
import logging
import os
import secrets
import sys
from collections.abc import Callable
from typing import Annotated, Any

from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BaseModel

from server import tools
from server.tools import QueryResult, TableDescription, TableList, ToolFailure

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


class StaticToken(TokenVerifier):
    """Accept the one token from MCP_BEARER_TOKEN."""

    def __init__(self, token: str) -> None:
        self._token = token.encode()

    async def verify_token(self, token: str) -> AccessToken | None:
        if not secrets.compare_digest(token.encode(), self._token):
            return None
        return AccessToken(token=token, client_id="static", scopes=[])


def _respond(tool: Callable[..., BaseModel], *args: Any) -> CallToolResult:
    """Run a tool and send back its result, or its error, as JSON."""
    try:
        body = tool(*args).model_dump(mode="json")
    except ToolFailure as e:
        # text only: clients check structured content against the output schema, even for errors
        return CallToolResult(content=[_json({"error": e.error, "message": str(e)})], is_error=True)
    return CallToolResult(content=[_json(body)], structured_content=body)


def _json(body: dict[str, Any]) -> TextContent:
    return TextContent(type="text", text=json.dumps(body, ensure_ascii=False))


def list_tables() -> Annotated[CallToolResult, TableList]:
    """List every table you can query, with its row count and a comment on what one row means.

    Start here. The comments point out things that are easy to get wrong, such as which
    tables have several rows per order.
    """
    return _respond(tools.list_tables)


def describe_table(table: str) -> Annotated[CallToolResult, TableDescription]:
    """Show one table: columns with types and comments, primary and foreign keys, 3 sample rows.

    Look at every table you plan to use before you write the query. Column names are not always
    spelled the way you would expect, and the keys show how tables join. `table` is a name from
    list_tables, without a schema.
    """
    return _respond(tools.describe_table, table)


def run_query(sql: str) -> Annotated[CallToolResult, QueryResult]:
    """Run one read-only Postgres SELECT and get back the columns and up to 200 rows.

    WITH, window functions, UNION and subqueries all work. These are rejected: anything that
    isn't a SELECT, more than one statement, system catalogs, functions outside a list of common
    aggregate, window, date, string and math functions, and queries over 4,000 characters.

    If `truncated` is true there were more than 200 rows, so aggregate or filter in SQL instead
    of working from a partial result. Text longer than 500 characters is cut. Queries are stopped
    after 5 seconds. Errors say what was wrong, so you can fix the query and try again.
    """
    return _respond(tools.run_query, sql)


def build_server(token: str | None = None) -> MCPServer:
    """Build the server, with bearer auth if a token is given."""
    auth = None
    if token:
        # the SDK wants an issuer for OAuth; with no resource URL it isn't used or advertised
        auth = AuthSettings(issuer_url="http://localhost", resource_server_url=None)
    server = MCPServer(
        "safe-sql",
        instructions="Read-only access to a Postgres database of Brazilian e-commerce orders.",
        version="0.1.0",
        log_level="WARNING",
        auth=auth,
        token_verifier=StaticToken(token) if token else None,
    )
    for tool in (list_tables, describe_table, run_query):
        server.add_tool(tool, annotations=READ_ONLY)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m server.main")
    parser.add_argument("--http", action="store_true", help="serve Streamable HTTP, not stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if not os.environ.get("DATABASE_URL_READONLY"):
        sys.exit("DATABASE_URL_READONLY is not set, see .env.example")
    # it warns about every statement it can't parse, and those end up in the audit log anyway
    logging.getLogger("sqlglot").setLevel(logging.ERROR)

    if not args.http:
        build_server().run()
        return
    token = os.environ.get("MCP_BEARER_TOKEN", "").strip()
    if not token:
        sys.exit("MCP_BEARER_TOKEN is not set; HTTP mode doesn't start without it")
    build_server(token).run("streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
