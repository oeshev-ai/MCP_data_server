"""Тесты запросов к SQLite."""

from tools.employees import list_departments, query_employees


def test_query_without_filters_returns_limited_rows() -> None:
    result = query_employees(limit=5)
    assert result.count == 12
    assert len(result.employees) == 5
    assert result.employees[0].full_name


def test_filter_by_department() -> None:
    result = query_employees(department="Разработка")
    assert result.count >= 1
    assert all(item.department == "Разработка" for item in result.employees)


def test_filter_by_name_substring() -> None:
    result = query_employees(name="Петрова")
    assert result.count == 1
    assert "Петрова" in result.employees[0].full_name


def test_filter_by_name_is_case_and_yo_insensitive() -> None:
    lower = query_employees(name="петрова")
    yo = query_employees(name="Федорова")
    assert lower.count == 1
    assert "Петрова" in lower.employees[0].full_name
    assert yo.count == 1
    assert "Фёдорова" in yo.employees[0].full_name


def test_filter_by_department_is_case_insensitive() -> None:
    result = query_employees(department="разработка")
    hr = query_employees(department="hr")
    assert result.count == 5
    assert all(item.department == "Разработка" for item in result.employees)
    assert hr.count == 3


def test_combined_filters_use_and() -> None:
    result = query_employees(name="Петрова", department="Продажи")
    assert result.count == 0
    assert result.employees == []


def test_sql_injection_in_name_returns_empty_list() -> None:
    result = query_employees(name="' OR '1'='1")
    assert result.count == 0
    assert result.employees == []


def test_like_wildcards_are_escaped() -> None:
    result = query_employees(name="%")
    assert result.count == 0


def test_limit_is_clamped() -> None:
    result = query_employees(limit=1000)
    assert len(result.employees) <= 100
    tiny = query_employees(limit=0)
    assert len(tiny.employees) == 1
    assert tiny.count == 12


def test_list_departments_includes_head_count() -> None:
    result = list_departments()
    names = {item.name for item in result.departments}
    assert names == {"Разработка", "Продажи", "HR"}
    assert all(item.head_count >= 1 for item in result.departments)
