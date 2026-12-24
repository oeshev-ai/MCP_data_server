"""Создание экземпляра FastMCP company-data."""

from mcp.server.fastmcp import FastMCP

from app.config import Settings, get_settings
from server.registry import register_all


def build_server(settings: Settings | None = None) -> FastMCP:
    runtime = settings or get_settings()
    mcp = FastMCP(
        name="company-data",
        instructions=(
            "Доступ к базе знаний, БД сотрудников и курсам валют компании TechFlow."
        ),
        host=runtime.mcp_host,
        port=runtime.mcp_port,
    )
    register_all(mcp)
    return mcp
