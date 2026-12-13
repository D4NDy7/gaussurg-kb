"""Хранилище графа знаний: набор именованных графов RDF в файлах Turtle.

Семантическая сеть, фреймовая модель, правила, сценарии, формы SHACL и
словарь отношений лежат в одном хранилище, но в разных именованных графах.
Каждое изменение немедленно записывается обратно в соответствующий файл,
поэтому перезапуск приложения не требуется и состояние не теряется.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator

from rdflib import Dataset, Graph, Literal, URIRef
from rdflib.namespace import RDF
from rdflib.term import Node

from .changelog import ChangeLog, term_to_text
from .config import GRAPH_FILES, GRAPH_URIS, KB_DIR, LOG_DIR, PREFIXES, SG

RDFS_LABEL = URIRef("http://www.w3.org/2000/01/rdf-schema#label")


@dataclass
class TripleChange:
    action: str  # add | remove
    triple: tuple[Node, Node, Node]
    graph: str


class KnowledgeStore:
    """Обёртка над rdflib Dataset с сохранением по каждому изменению."""

    def __init__(
        self,
        kb_dir: Path | str | None = None,
        log_dir: Path | str | None = None,
        auto_save: bool = True,
        journal: ChangeLog | None = None,
    ) -> None:
        self.kb_dir = Path(kb_dir or KB_DIR)
        self.log_dir = Path(log_dir or LOG_DIR)
        self.auto_save = auto_save
        self.journal = journal or ChangeLog(self.log_dir)
        self.dataset = Dataset(default_union=True)
        #: последние изменения, которые показывает панель «Что изменилось»
        self.changes: list[TripleChange] = []
        self.load_errors: list[str] = []
        self.load()

    # ==================================================================
    # Загрузка и сохранение
    # ==================================================================
    def load(self) -> None:
        self.dataset = Dataset(default_union=True)
        self.load_errors.clear()
        for name, filename in GRAPH_FILES.items():
            path = self.kb_dir / filename
            if not path.exists():
                self.load_errors.append(f"нет файла {path.name}")
                continue
            target = self.dataset.graph(GRAPH_URIS[name])
            try:
                target.parse(path, format="turtle")
            except Exception as exc:  # noqa: BLE001 - показываем ошибку в UI
                self.load_errors.append(f"{path.name}: {exc}")
        self.changes.clear()

    def save(self, name: str | None = None) -> None:
        names = [name] if name else list(GRAPH_FILES)
        self.kb_dir.mkdir(parents=True, exist_ok=True)
        for graph_name in names:
            path = self.kb_dir / GRAPH_FILES[graph_name]
            content = self.graph(graph_name).serialize(format="turtle")
            path.write_text(str(content), encoding="utf-8")

    # ==================================================================
    # Доступ к графам
    # ==================================================================
    def graph(self, name: str) -> Graph:
        if name not in GRAPH_FILES:
            raise KeyError(f"неизвестный именованный граф: {name}")
        return self.dataset.graph(GRAPH_URIS[name])

    @property
    def frames(self) -> Graph:
        return self.graph("frames")

    @property
    def semantic(self) -> Graph:
        return self.graph("semantic")

    @property
    def rules(self) -> Graph:
        return self.graph("rules")

    @property
    def scenarios(self) -> Graph:
        return self.graph("scenarios")

    @property
    def shapes(self) -> Graph:
        return self.graph("shapes")

    @property
    def vocab(self) -> Graph:
        return self.graph("vocab")

    def save_all(self) -> None:
        self.save()

    # ==================================================================
    # Изменения
    # ==================================================================
    def add_triple(
        self,
        graph_name: str,
        subject: Node,
        predicate: Node,
        obj: Node,
        *,
        save: bool = True,
    ) -> bool:
        graph = self.graph(graph_name)
        if (subject, predicate, obj) in graph:
            return False
        graph.add((subject, predicate, obj))
        self.changes.append(TripleChange("add", (subject, predicate, obj), graph_name))
        if save and self.auto_save:
            self.save(graph_name)
        return True

    def remove_triple(
        self,
        graph_name: str,
        subject: Node,
        predicate: Node,
        obj: Node,
        *,
        save: bool = True,
    ) -> bool:
        graph = self.graph(graph_name)
        if (subject, predicate, obj) not in graph:
            return False
        graph.remove((subject, predicate, obj))
        self.changes.append(
            TripleChange("remove", (subject, predicate, obj), graph_name)
        )
        if save and self.auto_save:
            self.save(graph_name)
        return True

    def diff_snapshot(self, graph_name: str) -> set[tuple[Node, Node, Node]]:
        return set(self.graph(graph_name))

    def apply_update(
        self,
        graph_name: str,
        sparql_update: str,
        *,
        save: bool = True,
    ) -> tuple[list[tuple[Node, Node, Node]], list[tuple[Node, Node, Node]]]:
        """Выполнить SPARQL Update и вернуть (добавленные, удалённые) триплеты."""
        graph = self.graph(graph_name)
        before = set(graph)
        graph.update(sparql_update)
        after = set(graph)
        added = sorted(after - before, key=str)
        removed = sorted(before - after, key=str)
        for triple in added:
            self.changes.append(TripleChange("add", triple, graph_name))
        for triple in removed:
            self.changes.append(TripleChange("remove", triple, graph_name))
        if save and self.auto_save and (added or removed):
            self.save(graph_name)
        return added, removed

    def clear_changes(self) -> None:
        self.changes.clear()

    def added_since(self, marker: int) -> list[TripleChange]:
        return [c for c in self.changes[marker:] if c.action == "add"]

    # ==================================================================
    # Запросы
    # ==================================================================
    def query(self, sparql: str):
        """SPARQL-запрос по объединению всех именованных графов."""
        return self.dataset.query(sparql, initNs=dict(PREFIXES))

    def select(self, sparql: str) -> list[dict[str, Node]]:
        result = self.dataset.query(sparql, initNs=dict(PREFIXES))
        rows: list[dict[str, Node]] = []
        for row in result:
            rows.append({str(var): row[var] for var in result.vars})
        return rows

    def ask(self, sparql: str) -> bool:
        result = self.dataset.query(sparql, initNs=dict(PREFIXES))
        return bool(result.askAnswer)

    def objects(self, subject: Node, predicate: Node) -> list[Node]:
        return list(self.dataset.objects(subject, predicate))

    def subject_of(self, predicate: Node, obj: Node) -> list[Node]:
        return list(self.dataset.subjects(predicate, obj))

    def one(self, subject: Node, predicate: Node, default: Node | None = None):
        values = list(self.dataset.objects(subject, predicate))
        return values[0] if values else default

    def label(self, node: Node) -> str:
        if isinstance(node, Literal):
            return str(node)
        for predicate in (RDFS_LABEL, SG.label):
            for label in self.dataset.objects(node, predicate):
                return str(label)
        return term_to_text(node)

    # ==================================================================
    # Служебные сведения о фреймах
    # ==================================================================
    def touch(self, frame: Node, author: str) -> None:
        """Обновить дату создания (если нет) и автора последнего изменения."""
        graph = self.frames
        if not list(graph.objects(frame, SG.created)):
            graph.add(
                (frame, SG.created, Literal(datetime.now().strftime("%Y-%m-%d")))
            )
        graph.set(
            (frame, SG.lastModifiedBy, Literal(author))
        )
        graph.set(
            (
                frame,
                SG.lastModifiedAt,
                Literal(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
        )
        if self.auto_save:
            self.save("frames")

    # ==================================================================
    # Диагностика
    # ==================================================================
    def dangling_references(self, target: Node) -> list[tuple[Node, Node, Node]]:
        """Триплеты, которые ссылаются на удаляемый узел."""
        found: list[tuple[Node, Node, Node]] = []
        for graph_name in GRAPH_FILES:
            for s, p, o in self.graph(graph_name).triples((None, None, target)):
                found.append((s, p, o))
        return found

    def dependents(self, target: Node, depth: int = 2) -> list[tuple[Node, Node, Node]]:
        """Транзитивные ссылки на узел (для демона IF-REMOVED)."""
        seen: set[Node] = {target}
        frontier = {target}
        found: list[tuple[Node, Node, Node]] = []
        for _ in range(depth):
            next_frontier: set[Node] = set()
            for node in frontier:
                for s, p, o in self.dataset.triples((None, None, node)):
                    found.append((s, p, o))
                    if s not in seen:
                        seen.add(s)
                        next_frontier.add(s)
                for s, p, o in self.dataset.triples((node, None, None)):
                    found.append((s, p, o))
                    if o not in seen and not isinstance(o, Literal):
                        seen.add(o)
                        next_frontier.add(o)
            frontier = next_frontier
        return found

    def stats(self) -> dict[str, int]:
        return {name: len(self.graph(name)) for name in GRAPH_FILES}

    def iter_graph(self, name: str) -> Iterator[tuple[Node, Node, Node]]:
        yield from self.graph(name)

    def triples(
        self, graph_name: str, pattern: tuple
    ) -> Iterable[tuple[Node, Node, Node]]:
        return self.graph(graph_name).triples(pattern)

    def remove_node(self, graph_name: str, node: Node, cascade: bool = False) -> None:
        graph = self.graph(graph_name)
        for triple in list(graph.triples((node, None, None))):
            graph.remove(triple)
            self.changes.append(TripleChange("remove", triple, graph_name))
        if cascade:
            for s, p, o in list(graph.triples((None, None, node))):
                graph.remove((s, p, o))
                self.changes.append(TripleChange("remove", (s, p, o), graph_name))
        if self.auto_save:
            self.save(graph_name)

    def rdf_type(self, node: Node) -> list[Node]:
        return list(self.dataset.objects(node, RDF.type))
