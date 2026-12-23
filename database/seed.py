"""Идемпотентная инициализация SQLite и демо-данные TechFlow.

Запуск: python -m database.seed
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.config import PROJECT_ROOT, get_settings

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

DEPARTMENTS: list[tuple[int, str, str]] = [
    (1, "Разработка", "Москва"),
    (2, "Продажи", "Санкт-Петербург"),
    (3, "HR", "Казань"),
]

EMPLOYEES: list[tuple[int, str, str, int, str, str]] = [
    (1, "Иванов Алексей Сергеевич", "Team Lead", 1, "a.ivanov@techflow.example", "2019-03-12"),
    (
        2,
        "Петрова Мария Игоревна",
        "Senior Backend Developer",
        1,
        "m.petrova@techflow.example",
        "2020-07-01",
    ),
    (
        3,
        "Сидоров Дмитрий Павлович",
        "Frontend Developer",
        1,
        "d.sidorov@techflow.example",
        "2021-02-15",
    ),
    (4, "Козлова Анна Викторовна", "QA Engineer", 1, "a.kozlova@techflow.example", "2021-11-08"),
    (
        5,
        "Новиков Павел Андреевич",
        "DevOps Engineer",
        1,
        "p.novikov@techflow.example",
        "2022-04-19",
    ),
    (6, "Смирнова Елена Олеговна", "Head of Sales", 2, "e.smirnova@techflow.example", "2018-09-03"),
    (7, "Волков Игорь Николаевич", "Account Manager", 2, "i.volkov@techflow.example", "2020-01-20"),
    (
        8,
        "Морозова Ольга Дмитриевна",
        "Sales Manager",
        2,
        "o.morozova@techflow.example",
        "2022-06-14",
    ),
    (9, "Лебедев Артём Сергеевич", "Sales Analyst", 2, "a.lebedev@techflow.example", "2023-03-01"),
    (
        10,
        "Кузнецова Наталья Александровна",
        "HR Director",
        3,
        "n.kuznetsova@techflow.example",
        "2017-05-22",
    ),
    (
        11,
        "Соколов Михаил Юрьевич",
        "HR Business Partner",
        3,
        "m.sokolov@techflow.example",
        "2021-08-30",
    ),
    (12, "Фёдорова Татьяна Ивановна", "Recruiter", 3, "t.fedorova@techflow.example", "2023-10-02"),
]


def seed(db_path: Path | None = None) -> Path:
    """Создаёт схему и заполняет демо-данные. Повторный запуск безопасен."""
    path = db_path or get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)

    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with sqlite3.connect(path) as conn:
        conn.executescript(schema)
        conn.executemany(
            "INSERT OR IGNORE INTO departments (id, name, location) VALUES (?, ?, ?)",
            DEPARTMENTS,
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO employees
                (id, full_name, position, department_id, email, hire_date)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            EMPLOYEES,
        )
        conn.commit()
    return path


def main() -> None:
    path = seed()
    try:
        shown = path.relative_to(PROJECT_ROOT)
    except ValueError:
        shown = path
    print(f"Database ready: {shown}")


if __name__ == "__main__":
    main()
