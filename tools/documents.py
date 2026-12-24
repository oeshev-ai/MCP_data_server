"""Инструменты поиска и чтения документов базы знаний."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from app.config import get_settings
from tools.common import clamp, fold_text, log_tool

DOC_ID_RE = re.compile(r"^[\w\-./]+$")
HEADING_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
TOKEN_RE = re.compile(r"\w+", re.UNICODE)
ALLOWED_SUFFIXES = {".md", ".txt"}


class SearchHit(BaseModel):
    doc_id: str = Field(description="Относительный путь документа от каталога базы знаний")
    title: str = Field(description="Заголовок документа")
    score: int = Field(description="Релевантность: вхождения в текст + заголовок с весом 3")
    snippet: str = Field(description="Фрагмент текста вокруг первого совпадения")


class SearchResults(BaseModel):
    query: str
    total_found: int
    results: list[SearchHit]


class DocumentContent(BaseModel):
    doc_id: str
    title: str
    content: str
    truncated: bool
    size_chars: int


def _docs_dir() -> Path:
    return get_settings().docs_dir


def _extract_title(text: str, fallback: str) -> str:
    match = HEADING_RE.search(text)
    if match:
        return match.group(1).strip()
    return fallback


def _tokenize(query: str) -> list[str]:
    return [fold_text(token) for token in TOKEN_RE.findall(query) if len(token) >= 2]


def _yo_fold(value: str) -> str:
    """Ё/е без смены длины строки: нужно для смещений в исходном тексте."""
    return value.replace("ё", "е").replace("Ё", "Е")


def _token_pattern(token: str) -> re.Pattern[str]:
    return re.compile(re.escape(_yo_fold(token)), re.IGNORECASE)


def _count_occurrences(haystack: str, needle: str) -> int:
    if not needle:
        return 0
    return len(_token_pattern(needle).findall(_yo_fold(haystack)))


def _make_snippet(text: str, tokens: list[str], radius: int = 120) -> str:
    haystack = _yo_fold(text)
    first_index = -1
    match_len = 0
    for token in tokens:
        match = _token_pattern(token).search(haystack)
        if match and (first_index == -1 or match.start() < first_index):
            first_index = match.start()
            match_len = match.end() - match.start()
    if first_index == -1:
        snippet = text[: radius * 2].strip()
        return snippet + ("…" if len(text) > radius * 2 else "")

    start = max(0, first_index - radius)
    end = min(len(text), first_index + match_len + radius)
    snippet = text[start:end].replace("\n", " ").strip()
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet = snippet + "…"
    return snippet


def _iter_docs(docs_dir: Path) -> list[Path]:
    files: list[Path] = []
    root = docs_dir.resolve()
    for path in docs_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved.is_relative_to(root):
            files.append(path)
    return files


def _relative_doc_id(path: Path, docs_dir: Path) -> str:
    return path.resolve().relative_to(docs_dir.resolve()).as_posix()


@log_tool
def search_documents(
    query: Annotated[
        str,
        Field(description="Поисковый запрос, минимум 2 символа после trim"),
    ],
    max_results: Annotated[
        int,
        Field(description="Максимум документов в ответе, диапазон 1..20"),
    ] = 5,
) -> SearchResults:
    """Ищет Markdown/TXT документы базы знаний TechFlow по словам запроса.

    Используйте, когда нужно найти внутренние политики, FAQ или регламенты
    по ключевым словам (отпуск, VPN, командировка и т.п.). Возвращает
    ранжированный список с фрагментами текста. Пустой результат — не ошибка.
    """
    normalized = query.strip()
    if len(normalized) < 2:
        raise ToolError("Query must be at least 2 characters after strip")

    limit = clamp(max_results, 1, 20)
    tokens = _tokenize(normalized)
    if not tokens:
        raise ToolError("Query must be at least 2 characters after strip")
    docs_dir = _docs_dir()
    hits: list[SearchHit] = []

    for path in _iter_docs(docs_dir):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        title = _extract_title(text, path.stem)
        body_lower = text
        title_lower = title
        score = 0
        for token in tokens:
            score += _count_occurrences(body_lower, token)
            score += 3 * _count_occurrences(title_lower, token)
        if score <= 0:
            continue
        hits.append(
            SearchHit(
                doc_id=_relative_doc_id(path, docs_dir),
                title=title,
                score=score,
                snippet=_make_snippet(text, tokens),
            )
        )

    hits.sort(key=lambda item: (-item.score, item.doc_id))
    selected = hits[:limit]
    return SearchResults(query=normalized, total_found=len(hits), results=selected)


def _resolve_document(doc_id: str) -> Path:
    cleaned = doc_id.strip()
    if (
        not cleaned
        or ".." in cleaned
        or cleaned.endswith((".", " "))
        or not DOC_ID_RE.fullmatch(cleaned)
    ):
        raise ToolError("Access denied: path outside docs directory")

    docs_dir = _docs_dir().resolve()
    candidate = (docs_dir / cleaned).resolve()
    if not candidate.is_relative_to(docs_dir):
        raise ToolError("Access denied: path outside docs directory")
    if candidate.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ToolError("Access denied: unsupported document type")
    return candidate


@log_tool
def read_document(
    doc_id: Annotated[
        str,
        Field(
            description="Идентификатор документа: относительный путь, например vacation_policy.md"
        ),
    ],
    max_chars: Annotated[
        int,
        Field(description="Максимум символов содержимого, диапазон 100..100000"),
    ] = 20000,
) -> DocumentContent:
    """Читает документ базы знаний по doc_id из результата search_documents.

    Применяйте после поиска, когда нужен полный текст политики или инструкции.
    Путь проверяется: выход за каталог docs запрещён.
    Читаются только файлы .md и .txt.
    """
    path = _resolve_document(doc_id)
    docs_dir = _docs_dir().resolve()
    canonical_id = path.relative_to(docs_dir).as_posix()
    if not path.is_file():
        raise ToolError(f"Document not found: {canonical_id}")

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ToolError(f"Document not found: {canonical_id}") from exc

    limit = clamp(max_chars, 100, 100_000)
    truncated = len(text) > limit
    content = text[:limit] if truncated else text
    title = _extract_title(text, path.stem)
    return DocumentContent(
        doc_id=canonical_id,
        title=title,
        content=content,
        truncated=truncated,
        size_chars=len(text),
    )


def register(mcp: FastMCP) -> None:
    mcp.tool()(search_documents)
    mcp.tool()(read_document)
