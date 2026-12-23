"""Создание экземпляра FastMCP company-data."""

from mcp.server.fastmcp import FastMCP

from server.registry import register_all


def build_server() -> FastMCP:
    mcp = FastMCP(
        name="company-data",
        instructions=(
            "Доступ к базе знаний, БД сотрудников и курсам валют компании TechFlow."
        ),
    )
    register_all(mcp)
    return mcp
