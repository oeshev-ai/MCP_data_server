"""Регистрация модулей инструментов.

Чтобы добавить новый инструмент: создайте модуль в tools/ с функцией
register(mcp) и добавьте модуль в TOOL_MODULES.
"""

from mcp.server.fastmcp import FastMCP

from tools import currency, documents, employees

TOOL_MODULES = (
    documents,
    employees,
    currency,
)


def register_all(mcp: FastMCP) -> None:
    for module in TOOL_MODULES:
        module.register(mcp)
