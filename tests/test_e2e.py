"""E2E: сервер по stdio и streamable-http, initialize, list_tools и вызовы инструментов."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TOOLS = {
    "search_documents",
    "read_document",
    "query_employees",
    "get_exchange_rates",
    "list_departments",
}


def _server_params() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.main"],
        env={"PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"},
        cwd=str(ROOT),
    )


@pytest.mark.asyncio
async def test_stdio_server_lists_and_calls_tools() -> None:
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.serverInfo.name == "company-data"

            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            assert EXPECTED_TOOLS.issubset(names)
            for tool in tools.tools:
                if tool.name in EXPECTED_TOOLS:
                    assert tool.inputSchema
                    assert tool.inputSchema.get("type") == "object"

            search = await session.call_tool(
                "search_documents",
                {"query": "отпуск", "max_results": 3},
            )
            assert search.isError is False
            assert search.structuredContent is not None
            assert search.structuredContent["total_found"] >= 1
            assert search.structuredContent["results"]

            employees = await session.call_tool(
                "query_employees",
                {"department": "Разработка"},
            )
            assert employees.isError is False
            assert employees.structuredContent is not None
            assert employees.structuredContent["count"] >= 1
            assert employees.structuredContent["employees"]

            doc_id = search.structuredContent["results"][0]["doc_id"]
            document = await session.call_tool("read_document", {"doc_id": doc_id})
            assert document.isError is False
            assert document.structuredContent is not None
            assert document.structuredContent["content"]

            departments = await session.call_tool("list_departments", {})
            assert departments.isError is False
            assert departments.structuredContent is not None
            assert departments.structuredContent["departments"]


@pytest.mark.asyncio
async def test_tool_error_sets_is_error() -> None:
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(
                "read_document",
                {"doc_id": "../TZ.md"},
            )
            assert result.isError is True


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        return int(sock.getsockname()[1])


def _wait_for_tcp(host: str, port: int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    last_error: OSError | None = None
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError as exc:
            last_error = exc
            time.sleep(0.1)
    raise TimeoutError(f"Server did not become ready on {host}:{port}: {last_error}")


@pytest.mark.asyncio
async def test_http_server_lists_and_calls_search() -> None:
    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "MCP_TRANSPORT": "streamable-http",
            "MCP_HOST": "127.0.0.1",
            "MCP_PORT": str(port),
        }
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.main"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for_tcp("127.0.0.1", port, timeout=10.0)
        url = f"http://127.0.0.1:{port}/mcp"
        async with streamable_http_client(url) as (read, write, _get_session_id):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert init.serverInfo.name == "company-data"

                tools = await session.list_tools()
                names = {tool.name for tool in tools.tools}
                assert EXPECTED_TOOLS.issubset(names)

                search = await session.call_tool(
                    "search_documents",
                    {"query": "отпуск", "max_results": 3},
                )
                assert search.isError is False
                assert search.structuredContent is not None
                assert search.structuredContent["total_found"] >= 1
                assert search.structuredContent["results"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
