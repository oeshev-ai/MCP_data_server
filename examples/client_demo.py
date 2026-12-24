"""Демо-клиент MCP: stdio или Streamable HTTP, вызовы всех инструментов."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult

ROOT = Path(__file__).resolve().parents[1]
STDIO_LOG_PATH = Path(__file__).resolve().parent / "demo_output.log"
HTTP_LOG_PATH = Path(__file__).resolve().parent / "demo_output_http.log"
DEFAULT_HTTP_URL = "http://127.0.0.1:8000/mcp"


class Transcript:
    def __init__(self, log_path: Path) -> None:
        self.lines: list[str] = []
        self.log_path = log_path

    def write(self, message: str) -> None:
        print(message)
        self.lines.append(message)

    def dump(self) -> None:
        self.log_path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def _serialize_result(result: CallToolResult) -> dict[str, Any]:
    content = []
    for block in result.content:
        text = getattr(block, "text", None)
        content.append(text if text is not None else block.model_dump(mode="json"))
    return {
        "isError": result.isError,
        "structuredContent": result.structuredContent,
        "content": content,
    }


async def _call(
    session: ClientSession,
    log: Transcript,
    name: str,
    arguments: dict[str, Any],
) -> CallToolResult:
    log.write(f"\n=== call_tool {name} args={json.dumps(arguments, ensure_ascii=False)} ===")
    result = await session.call_tool(name, arguments)
    payload = _serialize_result(result)
    log.write(json.dumps(payload, ensure_ascii=False, indent=2))
    if result.isError:
        raise RuntimeError(f"Tool {name} returned isError=true")
    return result


async def _run_session(session: ClientSession, log: Transcript) -> None:
    init = await session.initialize()
    log.write("\n=== initialize ===")
    log.write(f"server={init.serverInfo.name} version={init.serverInfo.version}")
    log.write(f"instructions={init.instructions}")

    tools = await session.list_tools()
    names = [tool.name for tool in tools.tools]
    log.write("\n=== tools/list ===")
    for tool in tools.tools:
        log.write(f"- {tool.name}: {tool.description}")
    log.write(f"tool_names={names}")

    expected = {
        "search_documents",
        "read_document",
        "query_employees",
        "get_exchange_rates",
        "list_departments",
    }
    missing = expected.difference(names)
    if missing:
        raise RuntimeError(f"Missing tools: {sorted(missing)}")

    search = await _call(
        session,
        log,
        "search_documents",
        {"query": "отпуск", "max_results": 3},
    )
    structured = search.structuredContent or {}
    results = structured.get("results") or []
    if not results:
        raise RuntimeError("search_documents returned no hits for 'отпуск'")
    doc_id = results[0]["doc_id"]

    await _call(session, log, "read_document", {"doc_id": doc_id})
    await _call(session, log, "list_departments", {})
    await _call(session, log, "query_employees", {"department": "Разработка"})
    await _call(
        session,
        log,
        "get_exchange_rates",
        {"base": "USD", "symbols": ["EUR", "RUB"]},
    )
    await _call(
        session,
        log,
        "get_exchange_rates",
        {"base": "USD", "symbols": ["EUR", "RUB"]},
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Демо-клиент MCP company-data")
    parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default="stdio",
        help="stdio поднимает сервер сам; http подключается к уже запущенному серверу",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_HTTP_URL,
        help="URL Streamable HTTP endpoint, используется только с --transport http",
    )
    return parser.parse_args()


async def main() -> None:
    args = _parse_args()
    log_path = HTTP_LOG_PATH if args.transport == "http" else STDIO_LOG_PATH
    log = Transcript(log_path)
    log.write(f"demo started at {datetime.now(UTC).isoformat()}")
    log.write(f"python={sys.executable}")
    log.write(f"root={ROOT}")

    if args.transport == "http":
        log.write("transport=http")
        log.write(f"url={args.url}")
        async with streamable_http_client(args.url) as (read, write, _get_session_id):
            async with ClientSession(read, write) as session:
                await _run_session(session, log)
    else:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.main"],
            env={"PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"},
            cwd=str(ROOT),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await _run_session(session, log)

    log.write("\nDEMO OK")
    log.dump()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"DEMO FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
