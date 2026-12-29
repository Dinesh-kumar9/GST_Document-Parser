"""Tests for the skeleton itself. These run now."""

import ast
import sqlite3

import pytest

from gstcheck import agent, checks, export, files, pipeline, store  # noqa: F401
from gstcheck.config import ROOT, load_settings
from gstcheck.models import KEY_FIELDS, REQUIRED_FIELDS, REQUIRED_LINE_FIELDS, Invoice, InvoiceLine
from gstcheck.readers import base, gemini, groq  # noqa: F401


def imported_modules(path: str) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse((ROOT / path).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def test_all_13_checks_are_listed():
    assert list(checks.ALL_CHECKS) == [f"C{number}" for number in range(1, 14)]


@pytest.mark.parametrize("path", ["gstcheck/checks.py", "gstcheck/gstr2b.py"])
def test_checks_use_no_ai_network_or_database(path):
    names = imported_modules(path)
    project = {name for name in names if name.startswith("gstcheck")}
    assert all(name.startswith(("gstcheck.config", "gstcheck.models", "gstcheck.checks")) for name in project)
    assert not {"sqlite3", "urllib", "socket"} & names


def test_agent_cannot_reach_the_database():
    names = imported_modules("gstcheck/agent.py")
    assert not {"sqlite3", "gstcheck.store", "gstcheck.pipeline"} & names


def test_required_fields_exist():
    assert set(REQUIRED_FIELDS) <= set(Invoice.model_fields)
    assert set(REQUIRED_LINE_FIELDS) <= set(InvoiceLine.model_fields)
    assert set(KEY_FIELDS) - {"total_tax"} <= set(Invoice.model_fields)


def test_database_tables_are_created():
    connection = store.connect(":memory:")
    names = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"clients", "invoices", "ai_calls", "audit"} <= names


def test_same_ai_answer_is_saved_once():
    connection = store.connect(":memory:")
    insert = (
        "INSERT INTO ai_calls (file_hash, purpose, model, prompt_version, seconds,"
        " input_tokens, output_tokens, error, created_at)"
        " VALUES ('abc', 'read', 'm', 'v1', 1, 0, 0, ?, '2026-12-29')"
    )
    connection.execute(insert, ("timeout",))
    connection.execute(insert, ("timeout",))
    connection.execute(insert, (None,))
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(insert, (None,))


def test_keys_are_hidden_when_settings_are_printed(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-a")
    monkeypatch.setenv("GROQ_API_KEY", "secret-b")
    assert "secret" not in repr(load_settings())
