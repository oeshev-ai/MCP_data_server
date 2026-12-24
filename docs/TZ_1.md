# ТЗ: портфолио-апгрейд MCP_data_server (CI, лицензия, пины, HTTP-транспорт, кэш)

## Этап 0. Фиксы из ревью (если ещё не сделаны) — 0.5 ч

1. `tools/documents.py`, `search_documents`: `except (OSError, UnicodeDecodeError): continue` — битый не-UTF-8 файл не должен ронять весь поиск.
2. `tools/documents.py`, `_iter_docs`: отбрасывать файлы, у которых `path.resolve()` не `is_relative_to(docs_dir.resolve())` — согласовать политику с `read_document`.
3. `tools/common.py`, `log_tool`: убрать особый кейс `name` (`<redacted>`), логировать аргументы единообразно; в README одна строка: «логи содержат аргументы вызовов, данные демонстрационные».
4. Нитки одним коммитом (по желанию): убрать дубли `Field(default=...)` при дефолтах в сигнатуре; `create_function(..., deterministic=True)` для `norm_text`; плейсхолдеры вместо `D:\COURSE\...` в `examples/*.json`; `CRITICAL` в комментарии `LOG_LEVEL` в `.env.example`.

**Тесты:** +2 unit-теста (не-UTF-8 файл игнорируется; симлинк наружу игнорируется поиском). Итого 38.

## Этап 1. CI GitHub Actions + бейдж — 1 ч

`.github/workflows/ci.yml`:

```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
          cache: pip
          cache-dependency-path: |
            requirements.txt
            requirements-dev.txt
      - run: python -m pip install -r requirements-dev.txt
      - run: python -m database.seed
      - run: ruff check .
      - run: pytest -v
```

Важно: CI полностью **офлайн** — валютные тесты на `requests-mock`, e2e поднимает локальный subprocess, `client_demo.py` в pytest не входит. Никаких живых HTTP-вызовов в CI быть не должно (проверить и для новых тестов ниже).

В README первой строкой бейдж:
```markdown
[![CI](https://github.com/oeshev-ai/MCP_data_server/actions/workflows/ci.yml/badge.svg)](https://github.com/oeshev-ai/MCP_data_server/actions/workflows/ci.yml)
```

Критерий: оба джоба (3.11, 3.12) зелёные на первом же пуше.

## Этап 2. LICENSE + пин версий + Dependabot — 1 ч

**LICENSE:** MIT, `Copyright (c) 2026 oeshev-ai` (замени на имя, если хочешь). В README — бейдж `https://img.shields.io/github/license/oeshev-ai/MCP_data_server` и раздел «Лицензия».

**Пин версий** — набор, проверенный в ревью (Python 3.11.18, 36/36, ruff clean):

`requirements.txt`:
```text
mcp==1.30.0
pydantic==2.14.4
pydantic-settings==2.16.4
requests==2.34.2
```
`requirements-dev.txt`:
```text
-r requirements.txt
pytest==9.2.0
pytest-asyncio==1.5.0
requests-mock==1.12.1
ruff==0.17.8
```
Если на Windows какая-то версия не резолвится — сообщить, не ослаблять пины молча. В README: «версии запинены; обновление — осознанный бамп + прогон тестов». Полный lock транзитивных зависимостей (`uv pip compile requirements.txt -o requirements.lock --universal`) — опционально, `requirements.txt` остаётся основным артефактом.

**Dependabot** `.github/dependabot.yml`:
```yaml
version: 2
updates:
  - package-ecosystem: pip
    directory: "/"
    schedule:
      interval: weekly
    ignore:
      - dependency-name: mcp
        versions: [">=2"]
  - package-ecosystem: github-actions
    directory: "/"
    schedule:
      interval: weekly
```

## Этап 3. Streamable-HTTP транспорт — 3 ч

Второй транспорт рядом со stdio, без новых зависимостей (uvicorn/starlette уже тянутся за `mcp`).

**Конфиг** (`app/config.py`, новые поля + `.env.example`):

| Переменная | Default | Валидация |
|---|---|---|
| `MCP_TRANSPORT` | `stdio` | `Literal["stdio", "streamable-http"]` |
| `MCP_HOST` | `127.0.0.1` | непустая строка |
| `MCP_PORT` | `8000` | 1..65535 |

**Сервер:** `build_server(settings)` прокидывает `host`/`port` в `FastMCP(...)`; `app/main.py` → `mcp.run(transport=settings.mcp_transport)`. При HTTP — строка в stderr `Serving on http://host:port/mcp`. Логирование по-прежнему только stderr.

**Демо:** расширить `examples/client_demo.py` через argparse: `--transport {stdio,http}` (default `stdio`), `--url` (default `http://127.0.0.1:8000/mcp`). HTTP-ветка:
```python
from mcp.client.streamable_http import streamablehttp_client
async with streamablehttp_client(url) as (read, write, _get_session_id):
    async with ClientSession(read, write) as session:
        ...
```
Обрати внимание: `streamablehttp_client` отдаёт **3-tuple**, не 2. HTTP-сервер для демо запускается отдельно (`MCP_TRANSPORT=streamable-http python -m app.main` или compose) — это документировать. Лог HTTP-прогона — `examples/demo_output_http.log`, закоммитить. Stdio-ветка и её лог не меняются.

**Конфиги клиентов:**
- `examples/cursor_mcp_http.json`: `{"mcpServers": {"company-data-http": {"url": "http://127.0.0.1:8000/mcp"}}}`
- `examples/claude_desktop_config_http.json` — мост: `{"command": "npx", "args": ["-y", "mcp-remote", "http://127.0.0.1:8000/mcp"]}`
- Inspector:.transport «Streamable HTTP» + URL — скриншот в `docs/screenshots/`.

**Compose** (`docker-compose.yml`):
```yaml
services:
  mcp-company-data:
    build: .
    environment:
      MCP_TRANSPORT: streamable-http
      MCP_HOST: 0.0.0.0
      MCP_PORT: "8000"
    ports:
      - "127.0.0.1:8000:8000"
    healthcheck:
      test: ["CMD", "python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"]
      interval: 10s
      retries: 5
      start_period: 5s
```

**E2E-тест HTTP:** фикстура находит свободный порт (socket bind на 0), поднимает subprocess с `MCP_TRANSPORT=streamable-http`, ждёт TCP-готовности ≤10 с, затем `initialize` → `list_tools` → вызов `search_documents`, teardown — terminate + wait. Без живого интернета, работает в CI.

**Безопасность (обязательно в README):** аутентификации нет, bind по умолчанию на 127.0.0.1; наружу — только за reverse proxy с auth, это вне скоупа демо.

## Этап 4. Кэш курсов валют в SQLite — 3 ч

**Ключевое решение:** кэш — в **отдельном** `database/cache.db` (в `.gitignore`, создаётся лениво). `company.db` остаётся read-only — не ломать это свойство ради кэша.

**Схема** (создаётся модулем кэша при первом обращении, `timeout=5`):
```sql
CREATE TABLE IF NOT EXISTS api_cache (
    key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    fetched_at TEXT NOT NULL  -- ISO UTC
);
```

**Конфиг:** `CACHE_DB_PATH` (default `database/cache.db`, резолв от корня), `CACHE_TTL_SECONDS` (default `600`, `0` = кэш выключен).

**Логика `get_exchange_rates`:**
1. Валидация входа (как сейчас).
2. Ключ кэша = `base` (кэшируем полный набор rates, `symbols` фильтруем **после** чтения — не фрагментируем кэш).
3. Свежая запись (`now - fetched_at < TTL`) → возврат с `cached=true`.
4. Промах/протух → HTTP → upsert (`INSERT ... ON CONFLICT(key) DO UPDATE`) → возврат с `cached=false`.
5. **Stale-on-error:** API недоступен, но в кэше есть хоть какая-то запись → вернуть её с `cached=true, stale=true` + warning в stderr. Нет кэша → `ToolError` как раньше.
6. Любая ошибка sqlite (чтение/запись) → warning в stderr, работа без кэша. Кэш не имеет права ронять инструмент.

**Модель ответа:** `ExchangeRates` + поля `cached: bool = False`, `stale: bool = False` (outputSchema обновится сам). В payload кэша хранить только `{base, date, rates, source}`.

**Демо:** в `client_demo.py` добавить второй идентичный вызов `get_exchange_rates` — в логе должно быть видно `cached=false` → `cached=true`. Обновить оба лога.

**Тесты (requests-mock + tmp-кэш через `CACHE_DB_PATH` и `get_settings.cache_clear()`):**
- промах → 1 HTTP-запрос, `cached=false`;
- повтор в TTL → `call_count == 1`, `cached=true`;
- протухший TTL → повторный запрос (_expired_ проверять monkeypatch'ем источника времени, без реальных sleep);
- API down + протухший кэш → `stale=true`;
- API down + пустой кэш → `ToolError`;
- отказ записи кэша (patch на исключение) → инструмент отвечает.

## Этап 5. Упаковка: README, коммиты, релизы — 1.5 ч

- README: бейджи (CI, license), обновлённая диаграмма (два транспорта + cache.db), таблица инструментов с `cached`/`stale`, разделы «HTTP-транспорт», «Кэш и устойчивость», новые переменные в `.env.example`, troubleshooting (порт занят, неверный URL).
- **Коммиты — по одному на логический блок**, conventional prefixes. Ожидаемая история:
  1. `fix: search robustness (non-utf8 files, symlinks) + tests`
  2. `chore: uniform tool logging, minor cleanups`
  3. `ci: GitHub Actions matrix + badge`
  4. `chore: pin dependencies, MIT license, dependabot`
  5. `feat: streamable-http transport, demo/e2e/compose`
  6. `feat: sqlite cache for exchange rates with stale-on-error`
  7. `docs: README and env updates`
- Теги: `v1.0.0` — после коммитов 1–4 (принятый MVP), `v1.1.0` — после 5–7. На каждый — GitHub Release с краткими notes (фичи, ссылки на demo-логи и скриншоты).

## Чек-лист приёмки

- [ ] CI зелёный на 3.11 и 3.12; бейдж в README живой.
- [ ] LICENSE есть, GitHub распознаёт лицензию.
- [ ] Пины стоят; чистая установка по ним проходит тесты (это и доказывает CI).
- [ ] Stdio не сломан: старые тесты зелёные, `demo_output.log` воспроизводим.
- [ ] HTTP: сервер стартует, `client_demo.py --transport http` отрабатывает, лог и скриншот закоммичены, e2e-HTTP зелёный в CI.
- [ ] Кэш: второй вызов без HTTP (`call_count` проверен тестом), stale-on-error работает, `company.db` по-прежнему открывается read-only, `cache.db` в `.gitignore`.
- [ ] Тестов ≥ 46 (38 + HTTP-e2e + 6 кэш-кейсов, минимум), все офлайн.
- [ ] История коммитов по этапам, теги v1.0.0 / v1.1.0, релизы оформлены.
- [ ] `ruff check .` и `pytest` зелёные локально.
