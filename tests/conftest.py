"""Общие фикстуры тестов: приложение на копии базы знаний.

Каталог для тестовых копий создаётся самим тестом внутри .tmp, поэтому
каталог базы знаний репозитория никогда не изменяется.
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest

from gaussurg.app import KnowledgeApp
from gaussurg.config import BASE_DIR, KB_DIR

TEST_ROOT = BASE_DIR / ".tmp" / "tests"


@pytest.fixture()
def app(monkeypatch: pytest.MonkeyPatch):
    work = TEST_ROOT / uuid.uuid4().hex[:12]
    work.mkdir(parents=True, exist_ok=True)
    kb = work / "kb"
    shutil.copytree(KB_DIR, kb)
    logs = work / "logs"
    logs.mkdir()
    monkeypatch.setattr("gaussurg.store.LOG_DIR", logs)
    monkeypatch.setattr("gaussurg.app.LOG_DIR", logs)
    monkeypatch.setattr("gaussurg.rules.LOG_DIR", logs)
    monkeypatch.setattr("gaussurg.config.LOG_DIR", logs)
    application = KnowledgeApp(kb_dir=kb, auto_save=True)
    try:
        yield application
    finally:
        shutil.rmtree(work, ignore_errors=True)
