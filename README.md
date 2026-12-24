[![CI](https://github.com/oeshev-ai/MCP_data_server/actions/workflows/ci.yml/badge.svg)](https://github.com/oeshev-ai/MCP_data_server/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/oeshev-ai/MCP_data_server)](LICENSE)

# MCP-сервер company-data (TechFlow)

Единая точка доступа к внутренним данным вымышленной компании **TechFlow**: база знаний в Markdown, SQLite со сотрудниками и отделами, внешний REST API курсов валют. Сервер реализован на официальном MCP Python SDK (`mcp`, встроенный `FastMCP`) и работает по транспортам **stdio** и **Streamable HTTP** — его можно подключить к Cursor, Claude Desktop и MCP Inspector.

Легенда: внутренние документы на русском, справочник сотрудников, курсы валют для пересчёта прайса из долларов в рубли и евро.

## Архитектура

```text
MCP-клиент  ⇄  stdio / JSON-RPC          ⇄  FastMCP (company-data)
MCP-клиент  ⇄  Streamable HTTP /mcp      ⇄           │
                                                     ▼
                                               tools/*  (register)
                                      ┌──────────────┼──────────────┐
                                      ▼              ▼              ▼
                                 data/docs/     SQLite          REST API
                               Markdown/TXT   company.db    open.er-api.com
                                                   │              │
                                                   │              ▼
                                                   │         cache.db
                                                   │       (TTL-кэш курсов)
                                              read-only
```

Расширяемость построена на паттерне регистрации. Каждый модуль в `tools/` экспортирует `register(mcp)`, внутри которой объявляет инструменты через `@mcp.tool()`. `server/registry.py` вызывает `register` для списка модулей. Чтобы добавить инструмент, достаточно нового модуля и одной строки в реестре.

Точка входа `python -m app.main` читает настройки, пишет логи **только в stderr**, проверяет наличие БД и каталога документов и запускает `build_server(settings).run(transport=settings.mcp_transport)`. Для stdio stdout занят протоколом; для HTTP сервер слушает `MCP_HOST:MCP_PORT` и endpoint `/mcp`.

Относительные пути `DOCS_DIR`, `DB_PATH` и `CACHE_DB_PATH` резолвятся от корня проекта, а не от текущей директории: Claude Desktop и Cursor часто стартуют процесс с произвольным cwd.

## Инструменты

| Имя | Назначение | Параметры | Пример результата |
|---|---|---|---|
| `search_documents` | Поиск по базе знаний | `query: str`, `max_results: int = 5` (clamp 1..20) | `{query, total_found, results: [{doc_id, title, score, snippet}]}` |
| `read_document` | Чтение документа по `doc_id` | `doc_id: str`, `max_chars: int = 20000` (clamp 100..100000) | `{doc_id, title, content, truncated, size_chars}` |
| `query_employees` | Выборка сотрудников из SQLite | `name: str \| None`, `department: str \| None`, `limit: int = 20` (clamp 1..100) | `{count, employees: [...]}`; `count` — число совпадений, список обрезается по `limit` |
| `get_exchange_rates` | Курсы валют через REST API | `base: str = "USD"`, `symbols: list[str] \| None` | `{base, date, rates, source, cached, stale}` |
| `list_departments` | Справочник отделов | без параметров | `{departments: [{id, name, location, head_count}]}` |

Пустой поиск и пустая выборка сотрудников — успешный ответ, не ошибка. Ошибки инструментов возвращаются как `ToolError` (`isError=true`): короткий запрос, выход за каталог docs, отсутствующий файл, недоступный API без кэша.

Поля `cached` и `stale` у `get_exchange_rates`: `cached=true` — ответ взят из SQLite-кэша; `stale=true` — API недоступен, отдана последняя сохранённая запись.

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

Сервер вручную: `python -m app.main`. При `MCP_TRANSPORT=stdio` он молча ждёт JSON-RPC на stdin — так и должно быть.

Демо-клиент по умолчанию поднимает сервер subprocess'ом, печатает имя сервера и список инструментов, вызывает все инструменты (курсы — дважды) и пишет транскрипт в `examples/demo_output.log`.

Проверка качества:

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

CI в GitHub Actions гоняет те же проверки на Python 3.11 и 3.12 без живых HTTP-вызовов: валютные тесты используют `requests-mock`, e2e поднимает локальный subprocess.

## HTTP-транспорт

Второй транспорт включается переменными окружения, без дополнительных зависимостей: uvicorn и starlette уже приходят вместе с `mcp`.

```powershell
$env:MCP_TRANSPORT='streamable-http'
$env:MCP_HOST='127.0.0.1'
$env:MCP_PORT='8000'
python -m app.main
```

В stderr появится строка `Serving on http://127.0.0.1:8000/mcp`. HTTP-сервер для демо нужно запустить отдельно, затем:

```powershell
python examples\client_demo.py --transport http --url http://127.0.0.1:8000/mcp
```

Транскрипт HTTP-прогона — `examples/demo_output_http.log`.

Конфиги клиентов:

- Cursor: `examples/cursor_mcp_http.json` — поле `url` вместо `command`.
- Claude Desktop: `examples/claude_desktop_config_http.json` — мост `npx mcp-remote` на `http://127.0.0.1:8000/mcp`.
- MCP Inspector: транспорт **Streamable HTTP**, URL `http://127.0.0.1:8000/mcp`. Скриншоты: `docs/screenshots/inspector_http.png`, `docs/screenshots/inspector_http_tools.png`.

Docker Compose поднимает тот же HTTP-сервер:

```bash
docker compose up --build
```

Порт публикуется только на `127.0.0.1:8000`. Healthcheck проверяет TCP-доступность порта внутри контейнера.

## Кэш и устойчивость

Курсы валют кэшируются в отдельном файле `database/cache.db` (создаётся при первом успешном запросе, в git не попадает). `company.db` по-прежнему открывается только на чтение.

- Ключ кэша — базовая валюта `base`; полный набор `rates` хранится целиком, `symbols` фильтруются после чтения.
- Пока запись свежая (`CACHE_TTL_SECONDS`, по умолчанию 600), повторный вызов не ходит в сеть и возвращает `cached=true`.
- `CACHE_TTL_SECONDS=0` отключает кэш.
- Если API недоступен, но в кэше есть запись, инструмент возвращает её с `cached=true`, `stale=true` и пишет warning в stderr.
- Если API недоступен и кэша нет — `ToolError`.
- Ошибка чтения или записи SQLite не роняет инструмент: в stderr уходит warning, запрос обслуживается без кэша.
- Повреждённая запись кэша (нет `rates` или нечисловые значения) тоже не роняет инструмент: свежая такая запись считается промахом и запрос идёт в HTTP.

В демо-логах второй вызов `get_exchange_rates` показывает переход `cached=false` → `cached=true`.

## Подключение клиентов

Подставьте свой абсолютный путь к интерпретатору venv и корню проекта.

### Cursor

Скопируйте `examples/cursor_mcp.json` в `.cursor/mcp.json` либо в пользовательский MCP-конфиг Cursor. Для HTTP — `examples/cursor_mcp_http.json` при уже запущенном сервере.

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

Содержимое — тот же формат, что в `examples/claude_desktop_config.json`. Для HTTP используйте мост из `examples/claude_desktop_config_http.json`. После правки полностью перезапустите Claude Desktop.

### MCP Inspector

stdio:

```bash
npx @modelcontextprotocol/inspector python -m app.main
```

В Windows из корня проекта удобнее указать интерпретатор venv:

```powershell
npx @modelcontextprotocol/inspector .\.venv\Scripts\python.exe -m app.main
```

Для HTTP запустите сервер с `MCP_TRANSPORT=streamable-http`, откройте Inspector, выберите транспорт Streamable HTTP и URL `http://127.0.0.1:8000/mcp`.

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

- SQLite `company.db` открывается только на чтение: `file:...?mode=ro`. Кэш курсов пишется в отдельный `cache.db`.
- Все SQL-параметры передаются плейсхолдерами; пользовательский ввод не склеивается в текст запроса. Символы `%` и `_` в фильтре ФИО экранируются.
- `read_document` проверяет `doc_id` регулярным выражением, запрещает `..`, после `resolve()` требует, чтобы путь оставался внутри `DOCS_DIR`, и читает только `.md`/`.txt`. Поиск тоже отбрасывает файлы, чей resolved-путь выходит из каталога документов.
- HTTP-клиент курсов валют ходит с таймаутом, User-Agent и одним повтором при сетевой ошибке или HTTP 5xx, с короткой паузой перед повтором.
- Логи и диагностика идут в stderr, чтобы не ломать JSON-RPC. Логи содержат аргументы вызовов, данные демонстрационные.
- У Streamable HTTP нет аутентификации. По умолчанию сервер слушает `127.0.0.1`. Публиковать его наружу можно только за reverse proxy с auth — это вне скоупа демо.

## Troubleshooting

**Клиент не видит сервер.** Проверьте абсолютный путь к `python.exe` внутри `.venv`, наличие `PYTHONPATH` и что `python -m database.seed` уже создал `database/company.db`. После правки конфига перезапустите клиент.

**Сервер сразу завершается.** Смотрите stderr: обычно нет БД или каталога `data/docs`. Запустите seed из корня проекта.

**Ошибки разбора протокола / «мусор» в stdout.** Любой `print()` в stdout ломает MCP. Диагностика должна идти в stderr. Не оборачивайте запуск в скрипты, которые печатают баннеры.

**Сервер стартует из «чужой» директории.** Пути в настройках резолвятся от корня репозитория. Если задаёте абсолютные `DOCS_DIR`/`DB_PATH`/`CACHE_DB_PATH` в `.env`, указывайте существующие пути.

**`get_exchange_rates` падает с unavailable.** Проверьте сеть и `EXCHANGE_API_BASE_URL`. Если в `cache.db` уже есть запись, инструмент может вернуть устаревшие курсы с `stale=true`. Для офлайн-проверки остальных инструментов этот вызов можно пропустить.

**Инструменты не появляются в Cursor.** Убедитесь, что сервер называется `company-data`, процесс не пишет в stdout и команда запуска совпадает с `python -m app.main` при выставленном `PYTHONPATH`.

**Порт занят.** Если `MCP_PORT=8000` уже слушает другой процесс, сервер не стартует. Освободите порт или задайте другой `MCP_PORT` и обновите URL клиента.

**Неверный URL HTTP.** Endpoint FastMCP — `/mcp`, не `/`. Для локального запуска: `http://127.0.0.1:8000/mcp`. `client_demo.py --transport http` подключается к уже запущенному серверу и сам процесс не поднимает.

## Лицензия

Проект распространяется по лицензии MIT. Полный текст — в файле [LICENSE](LICENSE).
