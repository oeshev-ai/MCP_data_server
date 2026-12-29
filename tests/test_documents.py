"""Тесты поиска и чтения документов."""

from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from app.config import PROJECT_ROOT
from tools.documents import read_document, search_documents


def test_search_ranks_vacation_policy_first() -> None:
    result = search_documents("отпуск", max_results=5)
    assert result.total_found >= 1
    assert result.results
    assert result.results[0].doc_id == "vacation_policy.md"
    assert result.results[0].score >= result.results[-1].score
    assert "отпуск" in result.results[0].snippet.lower()


def test_search_empty_result_is_not_error() -> None:
    result = search_documents("xyzzy_no_such_token_42", max_results=5)
    assert result.total_found == 0
    assert result.results == []


def test_search_rejects_short_query() -> None:
    with pytest.raises(ToolError, match="at least 2"):
        search_documents("я")


def test_search_keeps_tech_tokens_like_cpp() -> None:
    result = search_documents("C++", max_results=5)
    assert result.query == "C++"
    assert result.total_found == 0
    sharp = search_documents("C#", max_results=5)
    assert sharp.total_found == 0


def test_search_matches_russian_word_forms() -> None:
    base = search_documents("отпуск", max_results=5)
    inflected = search_documents("отпуске", max_results=5)
    employee = search_documents("сотрудника", max_results=5)
    assert inflected.total_found >= 1
    assert inflected.results[0].doc_id == "vacation_policy.md"
    assert base.results[0].doc_id == "vacation_policy.md"
    assert employee.total_found >= 1


def test_search_ignores_punctuation_and_yo() -> None:
    vpn = search_documents("VPN", max_results=5)
    vpn_dot = search_documents("VPN.", max_results=5)
    yo = search_documents("приём", max_results=5)
    ye = search_documents("прием", max_results=5)
    assert vpn.total_found == vpn_dot.total_found
    assert [hit.doc_id for hit in vpn.results] == [hit.doc_id for hit in vpn_dot.results]
    assert yo.total_found == ye.total_found == 1
    assert ye.results[0].doc_id == "remote_work.md"


def test_search_clamps_max_results() -> None:
    result = search_documents("сотрудник", max_results=100)
    assert len(result.results) <= 20


def test_read_document_returns_content() -> None:
    doc = read_document("vacation_policy.md")
    assert doc.doc_id == "vacation_policy.md"
    assert "отпуск" in doc.title.lower() or "Отпуск" in doc.title
    assert doc.truncated is False
    assert doc.size_chars == len(doc.content)
    assert doc.size_chars > 300


def test_read_document_truncates() -> None:
    doc = read_document("vacation_policy.md", max_chars=120)
    assert doc.truncated is True
    assert len(doc.content) == 120
    assert doc.size_chars > 120


def test_read_document_clamps_max_chars_low() -> None:
    doc = read_document("glossary.md", max_chars=10)
    assert len(doc.content) == 100
    assert doc.truncated is True


@pytest.mark.parametrize(
    "doc_id",
    [
        "../TZ.md",
        "..\\TZ.md",
        "foo/../../TZ.md",
        "/etc/passwd",
        "C:/Windows/win.ini",
    ],
)
def test_path_traversal_is_denied(doc_id: str) -> None:
    with pytest.raises(ToolError, match="Access denied|Invalid"):
        read_document(doc_id)


def test_missing_document() -> None:
    with pytest.raises(ToolError, match="Document not found"):
        read_document("no_such_file.md")


def test_read_document_rejects_unsupported_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "secret.json").write_text('{"token":"demo"}', encoding="utf-8")
    monkeypatch.setenv("DOCS_DIR", str(docs))
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        with pytest.raises(ToolError, match="unsupported document type"):
            read_document("secret.json")
    finally:
        get_settings.cache_clear()


def test_search_skips_non_utf8_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "ok.md").write_text("# Отпуск\nПравила отпуска\n", encoding="utf-8")
    (docs / "broken.md").write_bytes(b"\xff\xfe\x00broken")
    monkeypatch.setenv("DOCS_DIR", str(docs))
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        result = search_documents("отпуск", max_results=5)
        assert result.total_found == 1
        assert result.results[0].doc_id == "ok.md"
    finally:
        get_settings.cache_clear()


def test_search_skips_symlink_outside_docs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("# Секрет\nотпуск вне каталога\n", encoding="utf-8")
    (docs / "ok.md").write_text("# Отпуск\nПравила отпуска\n", encoding="utf-8")
    link = docs / "leak.md"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available")
    monkeypatch.setenv("DOCS_DIR", str(docs))
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        result = search_documents("отпуск", max_results=5)
        assert [hit.doc_id for hit in result.results] == ["ok.md"]
    finally:
        get_settings.cache_clear()


def test_docs_are_real_files() -> None:
    docs = PROJECT_ROOT / "data" / "docs"
    files = list(docs.glob("*.md"))
    assert 6 <= len(files) <= 8
