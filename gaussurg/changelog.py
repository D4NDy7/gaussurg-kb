"""Журнал изменений — данные для панели «Что изменилось» и файла журнала."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from rdflib import Graph, Literal, URIRef
from rdflib.term import Node


def term_to_text(term: Node) -> str:
    """Короткое читаемое имя терма: локальная часть IRI или литерал."""
    if isinstance(term, Literal):
        return f'"{term}"'
    text = str(term)
    if "#" in text:
        return text.rsplit("#", 1)[1]
    if "/" in text:
        return text.rstrip("/").rsplit("/", 1)[1]
    return text


@dataclass
class ChangeEntry:
    """Одно событие изменения базы знаний."""

    category: str
    title: str
    detail: str = ""
    triples: list[tuple[str, str, str]] = field(default_factory=list)
    status: str = "ok"  # ok | warn | error
    source: str = ""
    at: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))

    def triple_lines(self) -> list[str]:
        return [f"{s} — {p} — {o}" for s, p, o in self.triples]

    def as_dict(self) -> dict[str, Any]:
        return {
            "time": self.at,
            "category": self.category,
            "title": self.title,
            "detail": self.detail,
            "status": self.status,
            "source": self.source,
            "triples": self.triple_lines(),
        }


class ChangeLog:
    """Список событий одного сеанса работы с приложением."""

    MAX_ENTRIES = 300

    def __init__(self, log_dir: Path | None = None) -> None:
        self.entries: list[ChangeEntry] = []
        self.log_dir = log_dir

    # ------------------------------------------------------------------
    def add(
        self,
        category: str,
        title: str,
        detail: str = "",
        triples: list[tuple[Node, Node, Node]] | None = None,
        status: str = "ok",
        source: str = "",
    ) -> ChangeEntry:
        entry = ChangeEntry(
            category=category,
            title=title,
            detail=detail,
            triples=[
                (term_to_text(s), term_to_text(p), term_to_text(o))
                for s, p, o in (triples or [])
            ],
            status=status,
            source=source,
        )
        self.entries.append(entry)
        if len(self.entries) > self.MAX_ENTRIES:
            self.entries = self.entries[-self.MAX_ENTRIES :]
        self._append_to_file(entry)
        return entry

    # ------------------------------------------------------------------
    def _append_to_file(self, entry: ChangeEntry) -> None:
        if self.log_dir is None:
            return
        self.log_dir.mkdir(parents=True, exist_ok=True)
        with (self.log_dir / "changes.log").open("a", encoding="utf-8") as fh:
            fh.write(
                f"[{entry.at}] [{entry.status}] {entry.category}: {entry.title}"
            )
            if entry.detail:
                fh.write(f" | {entry.detail}")
            fh.write("\n")
            for line in entry.triple_lines():
                fh.write(f"    {line}\n")

    # ------------------------------------------------------------------
    def last(self, count: int = 20) -> list[ChangeEntry]:
        return self.entries[-count:][::-1]

    def clear(self) -> None:
        self.entries.clear()

    def dump(self, path: Path, title: str = "Журнал изменений") -> Path:
        """Выгрузить журнал в текстовый файл для пояснительной записки."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            fh.write(f"{title}\n")
            fh.write(f"Сформировано: {datetime.now():%Y-%m-%d %H:%M:%S}\n")
            fh.write("=" * 70 + "\n")
            for entry in self.entries:
                fh.write(
                    f"[{entry.at}] {entry.category} — {entry.title} ({entry.status})\n"
                )
                if entry.detail:
                    fh.write(f"    {entry.detail}\n")
                for line in entry.triple_lines():
                    fh.write(f"    * {line}\n")
                fh.write("\n")
        return path

    def triples_of(self, graph: Graph) -> list[tuple[Node, Node, Node]]:
        """Утилита для тестов: все триплеты, о которых журнал уже сообщил."""
        return [(URIRef(""), URIRef(""), URIRef(""))] if graph is None else []
