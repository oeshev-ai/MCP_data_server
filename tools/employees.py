"""Инструменты чтения сотрудников и отделов из SQLite."""

from __future__ import annotations

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from tools.common import clamp, fold_text, log_tool, readonly_db


class Employee(BaseModel):
    id: int
    full_name: str
    position: str
    department: str
    email: str | None
    hire_date: str


class EmployeeList(BaseModel):
    count: int
    employees: list[Employee]


class DepartmentInfo(BaseModel):
    id: int
    name: str
    location: str | None
    head_count: int


class DepartmentList(BaseModel):
    departments: list[DepartmentInfo]


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@log_tool
def query_employees(
    name: Annotated[
        str | None,
        Field(
            description=(
                "Подстрока ФИО, поиск без учёта позиции, регистра и буквы ё; "
                "спецсимволы LIKE экранируются"
            )
        ),
    ] = None,
    department: Annotated[
        str | None,
        Field(description="Имя отдела без учёта регистра, например «Разработка»"),
    ] = None,
    limit: Annotated[
        int,
        Field(description="Максимум записей, диапазон 1..100", default=20),
    ] = 20,
) -> EmployeeList:
    """Возвращает сотрудников TechFlow из SQLite с фильтром по ФИО и отделу.

    Используйте для вопросов «кто работает в разработке», «найди сотрудника
    по фамилии». Фильтры комбинируются по AND. Поиск не зависит от регистра
    и буквы ё. Без фильтров отдаёт первые limit записей. Поле count — число
    совпадений до LIMIT. Доступ только на чтение, запросы параметризованы.
    """
    capped = clamp(limit, 1, 100)
    name_filter = name.strip() if name is not None and name.strip() else None
    dept_raw = department.strip() if department is not None else ""
    department_filter = fold_text(dept_raw) if dept_raw else None
    like_pattern = (
        f"%{_escape_like(fold_text(name_filter))}%" if name_filter else None
    )

    where_sql = """
        FROM employees e
        JOIN departments d ON d.id = e.department_id
        WHERE (? IS NULL OR norm_text(e.full_name) LIKE ? ESCAPE '\\')
          AND (? IS NULL OR norm_text(d.name) = ?)
    """
    filter_params = [name_filter, like_pattern, department_filter, department_filter]

    with readonly_db() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS total {where_sql}", filter_params).fetchone()
        rows = conn.execute(
            f"""
            SELECT e.id, e.full_name, e.position, d.name AS department, e.email, e.hire_date
            {where_sql}
            ORDER BY e.id
            LIMIT ?
            """,
            [*filter_params, capped],
        ).fetchall()

    employees = [
        Employee(
            id=row["id"],
            full_name=row["full_name"],
            position=row["position"],
            department=row["department"],
            email=row["email"],
            hire_date=row["hire_date"],
        )
        for row in rows
    ]
    match_count = int(total["total"]) if total is not None else len(employees)
    return EmployeeList(count=match_count, employees=employees)


@log_tool
def list_departments() -> DepartmentList:
    """Возвращает справочник отделов TechFlow и число сотрудников в каждом.

    Удобно перед query_employees, чтобы узнать точные названия отделов
    и их расположение.
    """
    sql = """
        SELECT d.id, d.name, d.location, COUNT(e.id) AS head_count
        FROM departments d
        LEFT JOIN employees e ON e.department_id = d.id
        GROUP BY d.id, d.name, d.location
        ORDER BY d.id
    """
    with readonly_db() as conn:
        rows = conn.execute(sql).fetchall()

    departments = [
        DepartmentInfo(
            id=row["id"],
            name=row["name"],
            location=row["location"],
            head_count=row["head_count"],
        )
        for row in rows
    ]
    return DepartmentList(departments=departments)


def register(mcp: FastMCP) -> None:
    mcp.tool()(query_employees)
    mcp.tool()(list_departments)
