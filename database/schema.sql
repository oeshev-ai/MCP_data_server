CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    location TEXT
);
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY,
    full_name TEXT NOT NULL,
    position TEXT NOT NULL,
    department_id INTEGER NOT NULL REFERENCES departments(id),
    email TEXT UNIQUE,
    hire_date TEXT NOT NULL  -- ISO YYYY-MM-DD
);
