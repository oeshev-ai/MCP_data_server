[![CI](https://github.com/oeshev-ai/MCP_data_server/actions/workflows/ci.yml/badge.svg)](https://github.com/oeshev-ai/MCP_data_server/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/oeshev-ai/MCP_data_server)](LICENSE)

# MCP-сервер company-data (TechFlow)

Единая точка доступа к внутренним данным вымышленной компании **TechFlow**: база знаний в Markdown, SQLite со сотрудниками и отделами, внешний REST API курсов валют. Сервер реализован на официальном MCP Python SDK (`mcp`, встроенный `FastMCP`) и работает по транспорту **stdio** — его можно подключить к Cursor, Claude Desktop и MCP Inspector.

Легенда: внутренние документы на русском, справочник сотрудников, курсы валют для пересчёта прайса из долларов в рубли и евро.

## Архитектура

```text
MCP-клиент  ⇄  stdio / JSON-RPC  ⇄  FastMCP (company-data)
                                         │
                                         ▼
                                   tools/*  (register)
                          ┌──────────────┼──────────────┐
                          ▼              ▼              ▼
                     data/docs/     SQLite          REST API
                   Markdown/TXT   company.db    open.er-api.com
```

Расширяемость построена на паттерне регистрации. Каждый модуль в `tools/` экспортирует `register(mcp)`, внутри которой объявляет инструменты через `@mcp.tool()`. `server/registry.py` вызывает `register` для списка модулей. Чтобы добавить инструмент, достаточно нового модуля и одной строки в реестре.

Точка входа `python -m app.main` читает настройки, пишет логи **только в stderr** (stdout занят протоколом), проверяет наличие БД и каталога документов и запускает `build_server().run(transport="stdio")`.

Относительные пути `DOCS_DIR` и `DB_PATH` резолвятся от корня проекта, а не от текущей директории: Claude Desktop и Cursor часто стартуют процесс с произвольным cwd.

## Инструменты

| Имя | Назначение | Параметры | Пример результата |
|---|---|---|---|
| `search_documents` | Поиск по базе знаний | `query: str`, `max_results: int = 5` (clamp 1..20) | `{query, total_found, results: [{doc_id, title, score, snippet}]}` |
| `read_document` | Чтение документа по `doc_id` | `doc_id: str`, `max_chars: int = 20000` (clamp 100..100000) | `{doc_id, title, content, truncated, size_chars}` |
| `query_employees` | Выборка сотрудников из SQLite | `name: str \| None`, `department: str \| None`, `limit: int = 20` (clamp 1..100) | `{count, employees: [...]}`; `count` — число совпадений, список обрезается по `limit` |
| `get_exchange_rates` | Курсы валют через REST API | `base: str = "USD"`, `symbols: list[str] \| None` | `{base, date, rates, source}` |
| `list_departments` | Справочник отделов | без параметров | `{departments: [{id, name, location, head_count}]}` |

Пустой поиск и пустая выборка сотрудников — успешный ответ, не ошибка. Ошибки инструментов возвращаются как `ToolError` (`isError=true`): короткий запрос, выход за каталог docs, отсутствующий файл, недоступный API.

## Запуск

Требуется Python 3.11+. Версии зависимостей запинены; обновление — осознанный бамп + прогон тестов.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python -m database.seed
python examples\client_demo.py
```

На Linux/macOS:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m database.seed
python examples/client_demo.py
```

Сервер вручную: `python -m app.main`. Он молча ждёт JSON-RPC на stdin — так и должно быть для stdio.

Демо-клиент поднимает сервер subprocess'ом, печатает имя сервера и список инструментов, вызывает все инструменты и пишет транскрипт в `examples/demo_output.log`.

Проверка качества:

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

## Подключение клиентов

Подставьте свой абсолютный путь к интерпретатору venv и корню проекта.

### Cursor

Скопируйте `examples/cursor_mcp.json` в `.cursor/mcp.json` либо в пользовательский MCP-конфиг Cursor.

Windows:

```json
{
  "mcpServers": {
    "company-data": {
      "command": "C:\\ABS\\PATH\\MCP_data_server\\.venv\\Scripts\\python.exe",
      "args": ["-m", "app.main"],
      "env": { "PYTHONPATH": "C:\\ABS\\PATH\\MCP_data_server" }
    }
  }
}
```

Linux/macOS:

```json
{
  "mcpServers": {
    "company-data": {
      "command": "/ABS/PATH/mcp-company-data/.venv/bin/python",
      "args": ["-m", "app.main"],
      "env": { "PYTHONPATH": "/ABS/PATH/mcp-company-data" }
    }
  }
}
```

Вариант через uv (cwd задаёт `--directory`):

```json
{
  "mcpServers": {
    "company-data": {
      "command": "uv",
      "args": ["--directory", "/ABS/PATH/mcp-company-data", "run", "python", "-m", "app.main"]
    }
  }
}
```

После сохранения конфига перезапустите MCP-серверы в Cursor и проверьте, что появились инструменты `search_documents`, `read_document`, `query_employees`, `get_exchange_rates`, `list_departments`.

### Claude Desktop

Файл конфигурации:

- Windows: `%APPDATA%\Claude\claude_desktop_config.json`
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`

Содержимое — тот же формат, что в `examples/claude_desktop_config.json`. После правки полностью перезапустите Claude Desktop.

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector python -m app.main
```

В Windows из корня проекта удобнее указать интерпретатор venv:

```powershell
npx @modelcontextprotocol/inspector .\.venv\Scripts\python.exe -m app.main
```

Inspector откроет UI со списком инструментов и формой вызова.

### Docker (stdio)

```bash
docker build -t mcp-company-data .
docker run -i --rm mcp-company-data
```

Флаг `-i` обязателен, `-t` не используйте: клиенту нужен чистый stdin/stdout. Пример конфига:

```json
{
  "mcpServers": {
    "company-data": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "mcp-company-data"]
    }
  }
}
```

Альтернатива API курсов: [frankfurter.dev](https://www.frankfurter.dev/) не требует ключа, но не отдаёт RUB. Тогда смените `EXCHANGE_API_BASE_URL` и учитывайте другой формат ответа — текущий код рассчитан на `open.er-api.com`.

## Примеры запросов

1. «Какие у нас правила отпуска?»  
   Модель вызывает `search_documents` с `{"query": "отпуск", "max_results": 5}`, затем `read_document` с `{"doc_id": "vacation_policy.md"}`.

2. «Кто работает в разработке?»  
   Модель вызывает `query_employees` с `{"department": "Разработка"}`. При необходимости сначала `list_departments`, чтобы взять точное имя отдела.

3. «Найди сотрудника Петрову.»  
   `query_employees` с `{"name": "Петрова"}`.

4. «Пересчитай прайс из долларов в рубли и евро.»  
   `get_exchange_rates` с `{"base": "USD", "symbols": ["RUB", "EUR"]}`.

## Как добавить новый инструмент

На примере уже существующего `list_departments`:

1. Создайте модуль в `tools/` или добавьте функцию в существующий модуль, например `tools/employees.py`, с pydantic-моделью ответа и функцией `register(mcp)`, которая вешает `@mcp.tool()` на обработчик.
2. Импортируйте модуль в `server/registry.py` и добавьте его в кортеж `TOOL_MODULES`.
3. Перезапустите сервер и проверьте `tools/list`. Отдельный протокол и правки `app/main.py` не нужны.

Именно так `list_departments` попал в сервер: справочник отделов с `head_count` через `COUNT` и `JOIN`.

## Безопасность

- SQLite открывается только на чтение: `file:...?mode=ro`.
- Все SQL-параметры передаются плейсхолдерами; пользовательский ввод не склеивается в текст запроса. Символы `%` и `_` в фильтре ФИО экранируются.
- `read_document` проверяет `doc_id` регулярным выражением, запрещает `..`, после `resolve()` требует, чтобы путь оставался внутри `DOCS_DIR`, и читает только `.md`/`.txt`.
- HTTP-клиент курсов валют ходит с таймаутом, User-Agent и одним повтором при сетевой ошибке или HTTP 5xx, с короткой паузой перед повтором.
- Логи и диагностика идут в stderr, чтобы не ломать JSON-RPC. Логи содержат аргументы вызовов, данные демонстрационные.

## Troubleshooting

**Клиент не видит сервер.** Проверьте абсолютный путь к `python.exe` внутри `.venv`, наличие `PYTHONPATH` и что `python -m database.seed` уже создал `database/company.db`. После правки конфига перезапустите клиент.

**Сервер сразу завершается.** Смотрите stderr: обычно нет БД или каталога `data/docs`. Запустите seed из корня проекта.

**Ошибки разбора протокола / «мусор» в stdout.** Любой `print()` в stdout ломает MCP. Диагностика должна идти в stderr. Не оборачивайте запуск в скрипты, которые печатают баннеры.

**Сервер стартует из «чужой» директории.** Пути в настройках резолвятся от корня репозитория. Если задаёте абсолютные `DOCS_DIR`/`DB_PATH` в `.env`, указывайте существующие пути.

**`get_exchange_rates` падает с unavailable.** Проверьте сеть и `EXCHANGE_API_BASE_URL`. Для офлайн-проверки остальных инструментов этот вызов можно пропустить.

**Инструменты не появляются в Cursor.** Убедитесь, что сервер называется `company-data`, процесс не пишет в stdout и команда запуска совпадает с `python -m app.main` при выставленном `PYTHONPATH`.

## Лицензия

Проект распространяется по лицензии MIT. Полный текст — в файле [LICENSE](LICENSE).
