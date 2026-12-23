"""Демо-клиент MCP: поднимает сервер по stdio и вызывает все инструменты."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult

ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = Path(__file__).resolve().parent / "demo_output.log"


class Transcript:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write(self, message: str) -> None:
        print(message)
        self.lines.append(message)

    def dump(self) -> None:
        LOG_PATH.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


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


async def main() -> None:
    log = Transcript()
    log.write(f"demo started at {datetime.now(UTC).isoformat()}")
    log.write(f"python={sys.executable}")
    log.write(f"root={ROOT}")

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.main"],
        env={"PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"},
        cwd=str(ROOT),
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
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

    log.write("\nDEMO OK")
    log.dump()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"DEMO FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
