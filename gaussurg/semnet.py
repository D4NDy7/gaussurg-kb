"""Модель 1. Семантическая сеть: понятия, группы, словарь отношений,
описание вершины с наследованием, поиск пути в ширину и в глубину,
запросы по образцу и проверка сети на ошибки.

Поиск в глубину и в ширину реализован вручную, без готовых функций
графовых библиотек: студент должен показать порядок обхода вершин.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Literal as TypingLiteral

from rdflib import Literal, URIRef
from rdflib.term import Node

from .config import GROUPS, SG
from .store import KnowledgeStore

RDFS_LABEL = URIRef("http://www.w3.org/2000/01/rdf-schema#label")
SKOS_DEF = URIRef("http://www.w3.org/2004/02/skos/core#definition")
RDF_TYPE = URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")

#: Предикаты, которые не считаются содержательными свойствами понятия
META_PREDICATES = {
    SG.label,
    SKOS_DEF,
    SG.conceptGroup,
    SG.frame,
    SG.semanticConcept,
    SG.created,
    SG.lastModifiedBy,
    SG.lastModifiedAt,
    RDFS_LABEL,
    RDF_TYPE,
}


@dataclass
class Concept:
    iri: URIRef
    label: str
    group: str
    group_title: str
    definition: str = ""

    @property
    def key(self) -> str:
        return str(self.iri).rsplit("#", 1)[-1]


@dataclass
class RelationSpec:
    iri: URIRef
    label: str
    inverse_name: str
    family: str
    family_label: str
    domain_groups: list[str]
    range_groups: list[str]
    transitive: bool
    range_kind: str  # concept | literal

    @property
    def key(self) -> str:
        return str(self.iri).rsplit("#", 1)[-1]


@dataclass
class Issue:
    severity: str  # error | warning
    code: str
    message: str
    nodes: list[str] = field(default_factory=list)


@dataclass
class PathResult:
    method: str
    found: bool
    visited: list[str]
    path: list[str]
    edges: list[tuple[str, str, str]]  # (s, p, o)


class SemanticNetwork:
    """Запросы и проверки над графом семантической сети."""

    def __init__(self, store: KnowledgeStore) -> None:
        self.store = store

    # ==================================================================
    # Понятия и словарь
    # ==================================================================
    def concept(self, iri: Node) -> Concept:
        group = str(self.store.one(iri, SG.conceptGroup, Literal("")) or "")
        return Concept(
            iri=URIRef(str(iri)),
            label=self.store.label(iri),
            group=group,
            group_title=GROUPS.get(group, group or "без группы"),
            definition=str(self.store.one(iri, SKOS_DEF, Literal("")) or ""),
        )

    def concepts(self, group: str | None = None) -> list[Concept]:
        result: list[Concept] = []
        for iri in self.store.semantic.subjects(RDF_TYPE, SG.Concept):
            concept = self.concept(iri)
            if group is None or concept.group == group:
                result.append(concept)
        return sorted(result, key=lambda c: (c.group, c.label))

    def concept_map(self) -> dict[URIRef, Concept]:
        return {c.iri: c for c in self.concepts()}

    def relations(self) -> list[RelationSpec]:
        """Словарь отношений: имя, обратное имя, группы, транзитивность."""
        result: list[RelationSpec] = []
        for iri in self.store.vocab.subjects(RDF_TYPE, SG.Relation):
            family = self.store.one(iri, SG.relationFamily)
            result.append(
                RelationSpec(
                    iri=URIRef(str(iri)),
                    label=self.store.label(iri),
                    inverse_name=str(self.store.one(iri, SG.inverseName, Literal(""))),
                    family=self.store.label(family) if family else "",
                    family_label=self.store.label(family) if family else "",
                    domain_groups=[
                        str(g) for g in self.store.vocab.objects(iri, SG.allowedDomainGroup)
                    ],
                    range_groups=[
                        str(g) for g in self.store.vocab.objects(iri, SG.allowedRangeGroup)
                    ],
                    transitive=str(
                        self.store.one(iri, SG.transitive, Literal("false"))
                    ) == "true",
                    range_kind=str(
                        self.store.one(iri, SG.rangeKind, Literal("concept"))
                    ),
                )
            )
        return sorted(result, key=lambda r: (r.family_label, r.label))

    def relation(self, iri: Node) -> RelationSpec | None:
        for spec in self.relations():
            if spec.iri == iri:
                return spec
        return None

    def relation_iris(self) -> set[URIRef]:
        return {r.iri for r in self.relations()}

    # ==================================================================
    # Связи понятий
    # ==================================================================
    def links(self, include_meta: bool = False) -> list[tuple[URIRef, URIRef, URIRef]]:
        """Связи между понятиями сети (обе вершины — понятия)."""
        concept_iris = {c.iri for c in self.concepts()}
        found: list[tuple[URIRef, URIRef, URIRef]] = []
        for s, p, o in self.store.semantic.triples((None, None, None)):
            if p in META_PREDICATES and not include_meta:
                continue
            if isinstance(o, Literal):
                continue
            if s in concept_iris and o in concept_iris:
                found.append((s, p, o))
        return found

    def is_a_chain(self, iri: Node) -> list[tuple[URIRef, int]]:
        """Цепочка «является» вверх: [(предок, глубина), ...]."""
        chain: list[tuple[URIRef, int]] = []
        seen: set[Node] = {iri}
        frontier = [iri]
        depth = 0
        while frontier:
            depth += 1
            next_frontier: list[Node] = []
            for node in frontier:
                for parent in self.store.semantic.objects(node, SG.isA):
                    if parent in seen:
                        continue
                    seen.add(parent)
                    chain.append((URIRef(str(parent)), depth))
                    next_frontier.append(parent)
            frontier = next_frontier
        return chain

    def describe(self, iri: URIRef) -> dict:
        """Всё, что известно о понятии: собственные и унаследованные свойства."""
        cmap = self.concept_map()
        own: list[dict] = []
        inherited: list[dict] = []
        incoming: list[dict] = []
        for s, p, o in self.store.semantic.triples((iri, None, None)):
            if p in META_PREDICATES:
                continue
            own.append(
                {
                    "predicate": self._relation_label(p),
                    "predicate_iri": p,
                    "object": self._value_text(o, cmap),
                    "object_iri": o,
                    "object_group": cmap.get(o).group_title if o in cmap else "",
                }
            )
        for s, p, o in self.store.semantic.triples((None, None, iri)):
            if p in META_PREDICATES:
                continue
            incoming.append(
                {
                    "subject": cmap.get(s).label if s in cmap else self.store.label(s),
                    "predicate": self._relation_label(p),
                    "predicate_iri": p,
                }
            )
        for ancestor, depth in self.is_a_chain(iri):
            for s, p, o in self.store.semantic.triples((ancestor, None, None)):
                if p in META_PREDICATES:
                    continue
                inherited.append(
                    {
                        "predicate": self._relation_label(p),
                        "predicate_iri": p,
                        "object": self._value_text(o, cmap),
                        "object_iri": o,
                        "from": cmap.get(ancestor).label
                        if ancestor in cmap
                        else self.store.label(ancestor),
                        "from_iri": ancestor,
                        "depth": depth,
                    }
                )
        return {
            "concept": self.concept(iri),
            "own": own,
            "inherited": inherited,
            "incoming": incoming,
            "ancestors": [
                (cmap[a].label if a in cmap else self.store.label(a), d)
                for a, d in self.is_a_chain(iri)
            ],
        }

    def _relation_label(self, predicate: Node) -> str:
        spec = self.relation(predicate)
        return spec.label if spec else self.store.label(predicate)

    def _value_text(self, node: Node, cmap: dict) -> str:
        if isinstance(node, Literal):
            return str(node)
        concept = cmap.get(node)
        return concept.label if concept else self.store.label(node)

    # ==================================================================
    # Поиск пути: BFS и DFS, реализованы вручную
    # ==================================================================
    def _adjacent(self, node: Node) -> list[tuple[URIRef, str]]:
        """Соседи понятия по смысловым связям с направлением дуги."""
        neighbours: list[tuple[URIRef, str]] = []
        for s, p, o in self.store.semantic.triples((node, None, None)):
            if p in META_PREDICATES or isinstance(o, Literal):
                continue
            if (o, RDF_TYPE, SG.Concept) in self.store.semantic:
                neighbours.append((URIRef(str(o)), f"{self._relation_label(p)} →"))
        for s, p, o in self.store.semantic.triples((None, None, node)):
            if p in META_PREDICATES or isinstance(s, Literal):
                continue
            if (s, RDF_TYPE, SG.Concept) in self.store.semantic:
                neighbours.append((URIRef(str(s)), f"← {self._relation_label(p)}"))
        return neighbours

    def find_path(self, start: URIRef, goal: URIRef, method: str = "bfs") -> PathResult:
        if method not in {"bfs", "dfs"}:
            raise ValueError("method должен быть 'bfs' или 'dfs'")
        visited_order: list[URIRef] = []
        parent: dict[URIRef, tuple[URIRef, str] | None] = {start: None}
        seen: set[URIRef] = {start}
        found = start == goal

        if method == "bfs":
            queue: deque[URIRef] = deque([start])
            while queue:
                node = queue.popleft()
                visited_order.append(node)
                if node == goal:
                    found = True
                    break
                for neighbour, edge in self._adjacent(node):
                    if neighbour in seen:
                        continue
                    seen.add(neighbour)
                    parent[neighbour] = (node, edge)
                    queue.append(neighbour)
        else:
            stack: list[tuple[URIRef, bool]] = [(start, False)]
            while stack:
                node, processed = stack.pop()
                if processed:
                    continue
                if node in visited_order:
                    continue
                visited_order.append(node)
                if node == goal:
                    found = True
                    break
                stack.append((node, True))
                for neighbour, edge in reversed(self._adjacent(node)):
                    if neighbour in seen:
                        continue
                    seen.add(neighbour)
                    parent[neighbour] = (node, edge)
                    stack.append((neighbour, False))

        path: list[URIRef] = []
        edges: list[tuple[str, str, str]] = []
        if start == goal:
            path = [start]
        elif found and goal in parent:
            cursor: URIRef | None = goal
            while cursor is not None:
                path.append(cursor)
                link = parent.get(cursor)
                if link is None:
                    break
                previous, edge = link
                edges.append(
                    (
                        self.store.label(previous),
                        edge.strip(" →←"),
                        self.store.label(cursor),
                    )
                )
                cursor = previous
            path.reverse()
            edges.reverse()
        label = lambda n: self.store.label(n)  # noqa: E731
        return PathResult(
            method=method,
            found=found,
            visited=[label(n) for n in visited_order],
            path=[label(n) for n in path],
            edges=edges,
        )

    # ==================================================================
    # Проверка сети
    # ==================================================================
    def validate(self) -> list[Issue]:
        issues: list[Issue] = []
        cmap = self.concept_map()
        relations = {r.iri: r for r in self.relations()}

        for s, p, o in self.store.semantic.triples((None, None, None)):
            if p in META_PREDICATES or s not in cmap:
                continue
            spec = relations.get(p)
            if spec is None:
                issues.append(
                    Issue(
                        "error",
                        "unknown_relation",
                        f"Связь «{self.store.label(p)}» отсутствует в словаре отношений",
                        [self.store.label(s)],
                    )
                )
                continue
            source_group = cmap[s].group if s in cmap else ""
            if source_group and spec.domain_groups and source_group not in spec.domain_groups:
                issues.append(
                    Issue(
                        "error",
                        "domain_group",
                        f"Связь «{spec.label}» не соединяет понятия группы «{GROUPS.get(source_group, source_group)}»",
                        [self._name(s)],
                    )
                )
            if isinstance(o, Literal):
                if spec.range_kind != "literal":
                    issues.append(
                        Issue(
                            "error",
                            "literal_where_concept",
                            f"Связь «{spec.label}» должна вести к понятию, а ведёт к литералу «{o}»",
                            [self._name(s)],
                        )
                    )
                continue
            target_group = cmap[o].group if o in cmap else ""
            if target_group and spec.range_groups and target_group not in spec.range_groups:
                issues.append(
                    Issue(
                        "error",
                        "range_group",
                        f"Связь «{spec.label}» не может вести к понятию группы «{GROUPS.get(target_group, target_group)}»",
                        [self._name(s), self._name(o)],
                    )
                )

        # циклы в иерархии «является»
        for concept in self.concepts():
            if self._is_a_cycle(concept.iri):
                issues.append(
                    Issue(
                        "error",
                        "is_a_cycle",
                        f"Цикл в иерархии «является» вокруг понятия «{concept.label}»",
                        [concept.label],
                    )
                )

        # изолированные вершины
        linked: set[Node] = set()
        for s, p, o in self.links():
            linked.add(s)
            linked.add(o)
        for concept in self.concepts():
            if concept.iri not in linked:
                issues.append(
                    Issue(
                        "warning",
                        "isolated",
                        f"Понятие «{concept.label}» не связано ни с одной вершиной",
                        [concept.label],
                    )
                )

        # дубликаты подписей в одной группе
        seen_labels: dict[tuple[str, str], list[str]] = {}
        for concept in self.concepts():
            key = (concept.group, concept.label.strip().lower())
            seen_labels.setdefault(key, []).append(concept.key)
        for (group, label), keys in seen_labels.items():
            if len(keys) > 1:
                issues.append(
                    Issue(
                        "warning",
                        "duplicate_label",
                        f"Дубликат понятия «{label}» в группе «{GROUPS.get(group, group)}»",
                        keys,
                    )
                )
        return issues

    def _is_a_cycle(self, start: Node) -> bool:
        """Обнаружить цикл в иерархии «является» обходом в глубину."""
        visited: set[Node] = set()
        stack: list[Node] = [start]
        while stack:
            node = stack.pop()
            for parent in self.store.semantic.objects(node, SG.isA):
                if parent == start or parent in visited:
                    return True
                visited.add(parent)
                stack.append(parent)
        return False

    def _name(self, node: Node) -> str:
        return self.store.label(node)

    # ==================================================================
    # Фильтрация графа для визуализации
    # ==================================================================
    def graph_data(
        self,
        groups: Iterable[str] | None = None,
        relation_keys: Iterable[str] | None = None,
        highlight: Iterable[str] | None = None,
        visited: list[str] | None = None,
    ) -> dict:
        groups = set(groups) if groups else set(GROUPS)
        relations = {r.iri: r for r in self.relations()}
        if relation_keys:
            allowed = {
                iri for iri, spec in relations.items() if spec.key in set(relation_keys)
            }
        else:
            allowed = set(relations)

        selected = {c.iri: c for c in self.concepts() if c.group in groups}
        nodes = []
        for concept in selected.values():
            color = None
            if visited and concept.label in visited:
                color = "#F0C808"
            nodes.append(
                {
                    "id": concept.key,
                    "iri": str(concept.iri),
                    "label": concept.label,
                    "group": concept.group,
                    "group_title": concept.group_title,
                    "title": concept.definition,
                    "highlight": bool(highlight and concept.key in set(highlight)),
                    "visited": bool(visited and concept.label in visited),
                    "color": color,
                }
            )
        edges = []
        for s, p, o in self.links():
            if s not in selected or o not in selected or p not in allowed:
                continue
            spec = relations[p]
            edges.append(
                {
                    "source": str(s).rsplit("#", 1)[-1],
                    "target": str(o).rsplit("#", 1)[-1],
                    "label": spec.label,
                    "predicate": spec.key,
                    "transitive": spec.transitive,
                }
            )
        return {"nodes": nodes, "edges": edges}

    # ==================================================================
    # Запросы по образцу
    # ==================================================================
    def query_templates(self) -> list[dict]:
        """Пять видов запросов к сети, которые требуются в задании."""
        return [
            {
                "key": "attributes",
                "title": "Свойства понятия с наследованием по «является»",
                "question": "Какие свойства стадия обучения наследует от понятия «стадия пайплайна»?",
                "sparql": """SELECT ?source ?property ?value WHERE {
  ?source sg:isA* sg:C_TrainStage .
  ?source sg:hasProperty ?property .
  OPTIONAL { ?property sg:propertyValue ?value }
} ORDER BY ?source""",
            },
            {
                "key": "roles_objects",
                "title": "Какие роли выполняют процессы, создающие объект X",
                "question": "Кто выполняет процессы, создающие версию модели?",
                "sparql": """SELECT ?role ?process ?object WHERE {
  ?process sg:creates ?object .
  ?object sg:isA* sg:C_ModelVersion .
  ?role sg:performs ?process .
}""",
            },
            {
                "key": "constraints",
                "title": "Какие нормативы ограничивают объект",
                "question": "Какие правила ограничивают версию модели?",
                "sparql": """SELECT ?rule ?target WHERE {
  ?rule sg:constrains ?target .
  FILTER (?target = sg:C_ModelVersion)
}""",
            },
            {
                "key": "sequence",
                "title": "Последовательность операций по «предшествует»",
                "question": "В каком порядке идут стадии от подготовки кадров до регистрации?",
                "sparql": """SELECT ?step ?next WHERE {
  ?step sg:precedes ?next .
} ORDER BY ?step""",
            },
            {
                "key": "nary_event",
                "title": "N-арное отношение через вершину-событие",
                "question": "Кто, что и чем выполнял в конкретном прогоне эксперимента?",
                "sparql": """SELECT ?session ?role ?asset WHERE {
  ?session sg:instanceOf ?type .
  ?type sg:isA* sg:C_RunEvent .
  ?session sg:performedBy ?role .
  ?session sg:uses ?asset .
}""",
            },
        ]
