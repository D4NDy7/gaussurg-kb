"""Модель 2. Фреймовая модель: классы-прототипы, экземпляры, слоты
с указателями наследования U/S/R/O, проверка формами SHACL, демоны,
присоединённые процедуры, ризонер owlrl и запросы SPARQL.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS, XSD
from rdflib.term import Node

from .config import DEFAULT_KB_AUTHOR, SG, SH
from .store import KnowledgeStore, TripleChange

OWL_CLASS = URIRef("http://www.w3.org/2002/07/owl#Class")
OWL_DT = URIRef("http://www.w3.org/2002/07/owl#DatatypeProperty")
OWL_OP = URIRef("http://www.w3.org/2002/07/owl#ObjectProperty")
OWL_ANN = URIRef("http://www.w3.org/2002/07/owl#AnnotationProperty")


@dataclass
class SlotSpec:
    iri: URIRef
    label: str
    kind: str  # datatype | object
    range_iri: URIRef | None
    range_label: str
    pointer: str  # U | S | R | O
    default: Literal | URIRef | None
    unit: str
    owner: URIRef | None
    on_added: str | None
    on_removed: str | None
    if_needed: str | None
    note: str = ""

    @property
    def key(self) -> str:
        return str(self.iri).rsplit("#", 1)[-1]

    @property
    def demons(self) -> list[str]:
        return [
            f"IF-ADDED: {self.on_added}" if self.on_added else "",
            f"IF-REMOVED: {self.on_removed}" if self.on_removed else "",
            f"IF-NEEDED: {self.if_needed}" if self.if_needed else "",
        ]


@dataclass
class SlotRow:
    slot: str
    value: str
    type_label: str
    pointer: str
    acquisition: str
    demon: str
    origin: str
    slot_iri: URIRef
    editable: bool = True


@dataclass
class FrameClass:
    iri: URIRef
    label: str
    kind: str
    parents: list[URIRef] = field(default_factory=list)

    @property
    def key(self) -> str:
        return str(self.iri).rsplit("#", 1)[-1]


class FrameModelError(Exception):
    """Ошибка добавления или изменения фрейма."""


class FrameModel:
    """Операции над фреймовой моделью, лежащей в графе urn:kb:frames."""

    def __init__(self, store: KnowledgeStore, app: Any | None = None) -> None:
        self.store = store
        self.app = app
        self._procedure_cache: dict[str, Any] = {}
        self.last_demon_messages: list[str] = []

    # ==================================================================
    # Классы и иерархия
    # ==================================================================
    def frame_classes(self) -> list[FrameClass]:
        result: list[FrameClass] = []
        for iri in self.store.frames.subjects(RDF.type, OWL_CLASS):
            kind = self.store.one(iri, SG.frameKind)
            if kind is None:
                continue
            parents = [
                URIRef(str(p))
                for p in self.store.frames.objects(iri, RDFS.subClassOf)
                if isinstance(p, URIRef)
            ]
            result.append(
                FrameClass(
                    iri=URIRef(str(iri)),
                    label=self.store.label(iri),
                    kind=str(kind),
                    parents=parents,
                )
            )
        return sorted(result, key=lambda c: c.label)

    def class_map(self) -> dict[URIRef, FrameClass]:
        return {c.iri: c for c in self.frame_classes()}

    def ancestors(self, cls: URIRef) -> list[tuple[URIRef, int]]:
        """Предки класса по rdfs:subClassOf с глубиной."""
        result: list[tuple[URIRef, int]] = []
        seen = {cls}
        frontier = [cls]
        depth = 0
        while frontier:
            depth += 1
            next_frontier = []
            for node in frontier:
                for parent in self.store.frames.objects(node, RDFS.subClassOf):
                    if parent in seen:
                        continue
                    seen.add(parent)
                    result.append((URIRef(str(parent)), depth))
                    next_frontier.append(parent)
            frontier = next_frontier
        return result

    def descendants(self, cls: URIRef) -> list[URIRef]:
        result: list[URIRef] = []
        frontier = [cls]
        while frontier:
            node = frontier.pop()
            for child in self.store.frames.subjects(RDFS.subClassOf, node):
                if child not in result:
                    result.append(URIRef(str(child)))
                    frontier.append(child)
        return result

    def class_tree(self) -> list[dict]:
        """Дерево классов для интерфейса (AKO-иерархия)."""
        classes = self.frame_classes()
        by_iri = {c.iri: c for c in classes}
        children: dict[URIRef | None, list[FrameClass]] = {}
        for cls in classes:
            parent = cls.parents[0] if cls.parents and cls.parents[0] in by_iri else None
            children.setdefault(parent, []).append(cls)

        def build(parent: URIRef | None) -> list[dict]:
            nodes = []
            for cls in sorted(children.get(parent, []), key=lambda c: c.label):
                nodes.append(
                    {
                        "iri": cls.iri,
                        "label": cls.label,
                        "kind": cls.kind,
                        "instances": len(self.instances_of(cls.iri)),
                        "children": build(cls.iri),
                    }
                )
            return nodes

        return build(None)

    # ==================================================================
    # Экземпляры
    # ==================================================================
    def instances_of(self, cls: URIRef, include_subclasses: bool = True) -> list[URIRef]:
        targets = {cls}
        if include_subclasses:
            targets.update(self.descendants(cls))
        found: set[URIRef] = set()
        for target in targets:
            for subject in self.store.frames.subjects(RDF.type, target):
                if isinstance(subject, URIRef):
                    found.add(subject)
        return sorted(found, key=lambda n: self.store.label(n))

    def all_instances(self) -> list[URIRef]:
        found: set[URIRef] = set()
        for subject, _, obj in self.store.frames.triples((None, RDF.type, None)):
            if isinstance(subject, URIRef) and isinstance(obj, URIRef):
                if (obj, RDF.type, OWL_CLASS) in self.store.frames:
                    found.add(subject)
        return sorted(found, key=lambda n: self.store.label(n))

    def classes_of(self, frame: URIRef) -> list[URIRef]:
        return [
            URIRef(str(c))
            for c in self.store.frames.objects(frame, RDF.type)
            if isinstance(c, URIRef)
        ]

    def is_instance_of(self, frame: URIRef, cls: URIRef) -> bool:
        classes = self.classes_of(frame)
        if cls in classes:
            return True
        return any(cls in {a for a, _ in self.ancestors(c)} for c in classes)

    def frame_kind(self, node: URIRef) -> str:
        return str(self.store.one(node, SG.frameKind, Literal("instance")))

    # ==================================================================
    # Слоты и наследование значений
    # ==================================================================
    def slots_of(self, cls: URIRef) -> list[SlotSpec]:
        """Слоты класса, включая унаследованные от предков."""
        chain = [cls] + [a for a, _ in self.ancestors(cls)]
        slots: dict[URIRef, SlotSpec] = {}
        for owner in chain:
            for predicate in self._properties_of(owner):
                if predicate in slots:
                    continue
                slots[predicate] = self._slot_spec(predicate, owner)
        return sorted(slots.values(), key=lambda s: s.label)

    def _properties_of(self, owner: URIRef) -> list[URIRef]:
        found: list[URIRef] = []
        for predicate in self.store.frames.subjects(RDFS.domain, owner):
            if isinstance(predicate, URIRef):
                found.append(predicate)
        return found

    def _slot_spec(self, predicate: URIRef, owner: URIRef) -> SlotSpec:
        graph = self.store.frames
        kind = "object" if (predicate, RDF.type, OWL_OP) in graph else "datatype"
        range_iri = self.store.one(predicate, RDFS.range)
        default = self.store.one(predicate, SG.defaultValue)
        return SlotSpec(
            iri=predicate,
            label=self.store.label(predicate),
            kind=kind,
            range_iri=URIRef(str(range_iri)) if range_iri else None,
            range_label=self.store.label(range_iri) if range_iri else "литерал",
            pointer=str(self.store.one(predicate, SG.inheritance, Literal("S"))),
            default=default,
            unit=str(self.store.one(predicate, SG.unit, Literal("")) or ""),
            owner=owner,
            on_added=self.store.one(predicate, SG.onAdded),
            on_removed=self.store.one(predicate, SG.onRemoved),
            if_needed=self.store.one(predicate, SG.ifNeeded),
            note=str(self.store.one(predicate, SG.slotNote, Literal("")) or ""),
        )

    def shacl_bounds(self, slot: URIRef) -> dict[str, Any]:
        bounds: dict[str, Any] = {}
        graph = self.store.shapes
        for shape in graph.subjects(RDF.type, SH.NodeShape):
            for prop_shape in graph.objects(shape, SH.property):
                if (prop_shape, SH.path, slot) not in graph:
                    continue
                for key, name in (
                    (SH.minInclusive, "min"),
                    (SH.maxInclusive, "max"),
                    (SH.minCount, "min_count"),
                    (SH.maxCount, "max_count"),
                    (SH.datatype, "datatype"),
                    (SH["class"], "class"),
                ):
                    value = self.store.one(prop_shape, key)
                    if value is not None:
                        bounds[name] = value
                message = self.store.one(prop_shape, SH.message)
                if message is not None:
                    bounds["message"] = str(message)
        return bounds

    def slot_value(self, frame: URIRef, slot: SlotSpec) -> tuple[str, str, str]:
        """Значение слота: (текст, откуда, указатель)."""
        own = list(self.store.frames.objects(frame, slot.iri))
        if own:
            texts = ", ".join(self.store.label(v) for v in own)
            return texts, "задано в фрейме", slot.pointer
        if slot.if_needed:
            computed = self._call_if_needed(frame, slot)
            if computed is not None:
                return str(computed), "присоединённая процедура", slot.pointer
        if slot.pointer == "U":
            return "—", "уникальное значение, не наследуется", slot.pointer
        if slot.pointer == "R":
            bounds = self.shacl_bounds(slot.iri)
            low, high = bounds.get("min"), bounds.get("max")
            if low is not None or high is not None:
                return (
                    f"по регламенту: {low if low is not None else '−∞'} … "
                    f"{high if high is not None else '+∞'}",
                    "диапазон унаследован по AKO",
                    slot.pointer,
                )
            return str(slot.default or "—"), "значение по умолчанию", slot.pointer
        if slot.default is not None:
            return (
                self.store.label(slot.default),
                f"унаследовано от «{self.store.label(slot.owner)}»",
                slot.pointer,
            )
        return "—", "не задано", slot.pointer

    def frame_card(self, frame: URIRef) -> list[SlotRow]:
        """Карточка фрейма: слоты, значения, указатели, демоны, предок."""
        classes = self.classes_of(frame)
        class_map = self.class_map()
        if classes and classes[0] in class_map:
            cls = classes[0]
        else:
            # передан сам класс-прототип или фрейм без rdf:type класса
            cls = frame
        rows: list[SlotRow] = []
        for slot in self.slots_of(cls):
            value, origin, pointer = self.slot_value(frame, slot)
            acquisition = self._acquisition(slot, origin)
            rows.append(
                SlotRow(
                    slot=slot.label,
                    value=value,
                    type_label=slot.range_label,
                    pointer=pointer,
                    acquisition=acquisition,
                    demon="; ".join(d for d in slot.demons if d) or "—",
                    origin=origin,
                    slot_iri=slot.iri,
                    editable=slot.kind in {"datatype", "object"},
                )
            )
        return rows

    def _acquisition(self, slot: SlotSpec, origin: str = "") -> str:
        if origin.startswith("задано"):
            return "из базы данных"
        if slot.if_needed:
            return f"присоединённая процедура «{slot.if_needed}»"
        if origin.startswith("унаследовано") or slot.pointer in {"S", "R"}:
            return "наследование через AKO"
        if slot.pointer == "O":
            return "значение по умолчанию"
        return "из базы данных"

    # ==================================================================
    # Проверка SHACL
    # ==================================================================
    def validate(self, focus: URIRef | None = None) -> tuple[bool, list[str], str]:
        """Проверить граф фреймов формами SHACL. Возвращает (успех, сообщения, отчёт)."""
        import pyshacl

        data = Graph()
        for triple in self.store.frames:
            data.add(triple)
        conforms, report_graph, report_text = pyshacl.validate(
            data_graph=data,
            shacl_graph=self.store.shapes,
            inference="rdfs",
            advanced=True,
            aborts=False,
            focus_nodes=[focus] if focus is not None else None,
        )
        messages: list[str] = []
        for result in report_graph.subjects(RDF.type, SH.ValidationResult):
            focus_term = report_graph.value(result, SH.focusNode)
            focus_node = self.store.label(focus_term) if focus_term else "?"
            message_term = report_graph.value(result, SH.resultMessage)
            message = str(message_term) if message_term else "нарушение ограничения"
            path_term = report_graph.value(result, SH.resultPath)
            path_label = self.store.label(path_term) if path_term else ""
            messages.append(
                f"{focus_node}: {message}"
                + (f" (слот «{path_label}»)" if path_label else "")
            )
        return bool(conforms), messages, str(report_text)

    # ==================================================================
    # Создание и изменение фреймов
    # ==================================================================
    def _slug(self, label: str) -> str:
        mapping = {
            "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
            "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
            "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
            "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch",
            "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
        }
        text = "".join(mapping.get(ch, ch) for ch in label.lower())
        text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
        return text or "frame"

    def new_iri(self, label: str, prefix: str = "F") -> URIRef:
        candidate = f"{prefix}-{self._slug(label)}"
        if (SG[candidate], None, None) in self.store.frames:
            candidate = f"{candidate}-{uuid.uuid4().hex[:4]}"
        return SG[candidate]

    def create_class(
        self,
        label: str,
        parent: URIRef,
        author: str = DEFAULT_KB_AUTHOR,
        comment: str = "",
    ) -> URIRef:
        if not label.strip():
            raise FrameModelError("Не задано имя класса")
        iri = self.new_iri(label, "C")
        self.store.frames.add((iri, RDF.type, OWL_CLASS))
        self.store.frames.add((iri, RDFS.subClassOf, parent))
        self.store.frames.add((iri, RDFS.label, Literal(label, lang="ru")))
        self.store.frames.add((iri, SG.frameKind, Literal("object")))
        if comment:
            self.store.frames.add((iri, SG.slotNote, Literal(comment, lang="ru")))
        self.store.touch(iri, author)
        self.store.save("frames")
        return iri

    def create_instance(
        self,
        cls: URIRef,
        label: str,
        values: dict[URIRef, str],
        author: str = DEFAULT_KB_AUTHOR,
    ) -> tuple[URIRef | None, list[str]]:
        """Создать фрейм-экземпляр, проверить SHACL и запустить демонов."""
        if not label.strip():
            raise FrameModelError("Не задано имя экземпляра")
        iri = self.new_iri(label, "I")
        added: list[tuple] = []

        def add(subject: Node, predicate: Node, obj: Node) -> None:
            if (subject, predicate, obj) in self.store.frames:
                return
            self.store.frames.add((subject, predicate, obj))
            added.append((subject, predicate, obj))

        add(iri, RDF.type, cls)
        add(iri, RDFS.label, Literal(label, lang="ru"))
        add(iri, SG.frameKind, Literal("instance"))
        add(iri, SG.created, Literal(datetime.now().strftime("%Y-%m-%d")))
        add(iri, SG.lastModifiedBy, Literal(author))
        for slot_iri, raw in values.items():
            if raw is None or str(raw).strip() == "":
                continue
            value = self._coerce_literal(slot_iri, raw)
            add(iri, slot_iri, value)

        conforms, messages, _ = self.validate(focus=iri)
        if not conforms:
            for triple in added:
                self.store.frames.remove(triple)
            self.store.save("frames")
            return None, messages
        self.store.save("frames")
        for triple in added:
            self.store.changes.append(TripleChange("add", triple, "frames"))
        demon_messages = self._run_if_added(iri, values)
        if demon_messages:
            self.last_demon_messages = demon_messages
        return iri, []

    def set_slot(
        self,
        frame: URIRef,
        slot: URIRef,
        raw: str,
        author: str = DEFAULT_KB_AUTHOR,
    ) -> tuple[bool, list[str]]:
        """Изменить значение слота с проверкой SHACL и запуском демона."""
        old_values = list(self.store.frames.objects(frame, slot))
        value = self._coerce_literal(slot, raw)
        for old in old_values:
            self.store.frames.remove((frame, slot, old))
        self.store.frames.add((frame, slot, value))
        conforms, messages, _ = self.validate(focus=frame)
        if not conforms:
            self.store.frames.remove((frame, slot, value))
            for old in old_values:
                self.store.frames.add((frame, slot, old))
            self.store.save("frames")
            return False, messages
        self.store.touch(frame, author)
        self.store.save("frames")
        self.store.changes.append(TripleChange("add", (frame, slot, value), "frames"))
        result = self._invoke_slot_demon(frame, slot, value)
        return True, messages + ([result] if result else [])

    def _coerce_literal(self, slot: URIRef, raw: str) -> Node:
        spec = self._slot_spec(slot, self.store.one(slot, RDFS.domain) or SG.SystemComponent)
        if spec.kind == "object":
            text = str(raw).strip()
            if text.startswith("http"):
                return URIRef(text)
            if text.startswith("sg:"):
                return SG[text[3:]]
            for candidate in self.all_instances() + [c.iri for c in self.frame_classes()]:
                if self.store.label(candidate) == text:
                    return candidate
            return SG[text] if (SG[text], None, None) in self.store.frames else Literal(text, lang="ru")
        datatype = spec.range_iri
        text = str(raw).strip().replace(",", ".")
        if datatype == XSD.integer:
            return Literal(int(float(text)), datatype=XSD.integer)
        if datatype == XSD.decimal or datatype == XSD.double or datatype == XSD.float:
            # литерал создаётся из строки, иначе rdflib кладёт внутрь float и
            # проверка sh:datatype xsd:decimal в pySHACL падает
            return Literal(text, datatype=XSD.decimal)
        if datatype == XSD.boolean:
            return Literal(text.lower() in {"true", "1", "да", "yes"}, datatype=XSD.boolean)
        return Literal(text)

    def delete_frame(self, frame: URIRef) -> dict:
        """Удалить фрейм: сначала собрать висячие ссылки (демон IF-REMOVED)."""
        dependents = self.store.dependents(frame, depth=2)
        incoming = [
            (s, p, o)
            for s, p, o in self.store.dataset.triples((None, None, frame))
        ]
        report = {
            "frame": frame,
            "label": self.store.label(frame),
            "incoming": incoming,
            "dependents": [
                t for t in dependents if t not in incoming and t[0] != frame
            ],
        }
        return report

    def remove_frame(self, frame: URIRef, cascade: bool = False) -> list[str]:
        notes: list[str] = []
        incoming = list(self.store.dataset.triples((None, None, frame)))
        for graph_name in ("frames", "rules", "scenarios"):
            graph = self.store.graph(graph_name)
            for triple in list(graph.triples((None, None, frame))):
                graph.remove(triple)
            for triple in list(graph.triples((frame, None, None))):
                graph.remove(triple)
        for s, p, o in incoming:
            if p == SG.semanticConcept:
                notes.append(
                    f"Ссылка из семантической сети «{self.store.label(s)}» удалена"
                )
        self.store.save("frames")
        if cascade:
            notes.append(f"Каскадно удалено ссылок: {len(incoming)}")
        return notes

    # ==================================================================
    # Демоны
    # ==================================================================
    def _procedure(self, name: str):
        if self.app is None:
            return None
        registry = getattr(self.app, "procedures", {})
        return registry.get(name)

    def _invoke_slot_demon(self, frame: URIRef, slot: URIRef, value: Node) -> str | None:
        on_added = self.store.one(slot, SG.onAdded)
        if not on_added:
            return None
        procedure = self._procedure(str(on_added))
        if procedure is None:
            return f"демон {on_added} не найден в модуле процедур"
        return procedure(self.app, frame, slot, value)

    def _run_if_added(self, frame: URIRef, values: dict[URIRef, str]) -> list[str]:
        messages: list[str] = []
        for slot_iri, raw in values.items():
            if not str(raw).strip():
                continue
            value = self.store.one(frame, slot_iri)
            if value is None:
                continue
            message = self._invoke_slot_demon(frame, slot_iri, value)
            if message:
                messages.append(message)
        return messages

    def _call_if_needed(self, frame: URIRef, slot: SlotSpec) -> str | None:
        procedure = self._procedure(str(slot.if_needed or ""))
        if procedure is None:
            return None
        return procedure(self.app, frame, slot.iri, None)

    def run_if_removed(self, frame: URIRef) -> list[str]:
        """Демоны IF-REMOVED: при удалении узла ищем ссылки, которые повисли."""
        messages: list[str] = []
        seen: set[str] = set()
        for slot_iri in self.store.frames.subjects(SG.onRemoved, None):
            name = str(self.store.one(slot_iri, SG.onRemoved))
            if name in seen:
                continue
            seen.add(name)
            procedure = self._procedure(name)
            if procedure is not None:
                message = procedure(self.app, frame, URIRef(str(slot_iri)), None)
                if message:
                    messages.append(message)
        return messages

    # ==================================================================
    # Ризонер
    # ==================================================================
    def infer_types(self) -> list[tuple[URIRef, URIRef]]:
        """Вывести принадлежность экземпляров к родительским классам (owlrl)."""
        from owlrl import DeductiveClosure, OWLRL_Semantics

        graph = Graph()
        for triple in self.store.frames:
            graph.add(triple)
        DeductiveClosure(OWLRL_Semantics, rdfs_closure=True).expand(graph)
        explicit = set(self.store.frames)
        inferred: list[tuple[URIRef, URIRef]] = []
        for s, p, o in graph.triples((None, RDF.type, None)):
            if p != RDF.type or not isinstance(o, URIRef) or not isinstance(s, URIRef):
                continue
            if (s, RDF.type, o) in explicit:
                continue
            if o not in {c.iri for c in self.frame_classes()}:
                continue
            inferred.append((s, o))
        return inferred

    # ==================================================================
    # Запросы SPARQL к фреймам
    # ==================================================================
    def query_templates(self) -> list[dict]:
        return [
            {
                "key": "not_promoted",
                "title": "Версии модели, которые не стали чемпионом",
                "sparql": """SELECT ?version ?reason WHERE {
  ?version a sg:ModelVersion ;
           sg:promoted false ;
           sg:promotionReason ?reason .
}""",
            },
            {
                "key": "freesurgs_stages",
                "title": "Стадии, которые выполняются в окружении freesurgs",
                "sparql": """SELECT ?stage ?duration WHERE {
  ?stage a ?cls .
  ?cls rdfs:subClassOf* sg:Stage .
  ?stage sg:stageEnv "freesurgs" .
  OPTIONAL { ?stage sg:stageDurationS ?duration }
}""",
            },
            {
                "key": "decision_keep",
                "title": "Кандидаты, оставленные без продвижения по политике",
                "sparql": """SELECT ?version ?decision WHERE {
  ?version sg:promotionDecision ?decision .
  FILTER (?decision = sg:DecisionKeep)
}""",
            },
            {
                "key": "inherited_slots",
                "title": "Слоты, унаследованные по AKO, с указателем",
                "sparql": """SELECT ?slot ?pointer ?owner WHERE {
  ?slot sg:inheritance ?pointer ;
        rdfs:domain ?owner .
  ?owner a owl:Class .
  FILTER (?pointer IN ("S", "R", "O"))
} ORDER BY ?owner""",
            },
            {
                "key": "total_duration",
                "title": "Суммарная длительность стадий полного профиля",
                "sparql": """SELECT (SUM(?d) AS ?totalSeconds) WHERE {
  ?stage a ?cls ;
         sg:stageDurationS ?d ;
         sg:stageEnv ?env .
  ?cls rdfs:subClassOf* sg:Stage .
  FILTER (?env IN ("mlops", "surgsplat", "freesurgs"))
}""",
            },
        ]

    # ==================================================================
    # Визуализация сети фреймов
    # ==================================================================
    def graph_data(
        self, include_instances: bool = True, root: URIRef | None = None
    ) -> dict:
        classes = self.frame_classes()
        if root is not None:
            allowed = {root} | set(self.descendants(root))
            classes = [cls for cls in classes if cls.iri in allowed]
        nodes = [
            {
                "id": cls.key,
                "label": cls.label,
                "kind": cls.kind,
                "shape": "box",
                "color": {
                    "role": "#DCE6FF",
                    "object": "#E8F4E8",
                    "situation": "#FFF2D6",
                }.get(cls.kind, "#EEEEEE"),
            }
            for cls in classes
        ]
        edges = []
        class_keys = {cls.iri: cls.key for cls in classes}
        for cls in classes:
            for parent in cls.parents:
                if parent in class_keys:
                    edges.append(
                        {
                            "source": cls.key,
                            "target": class_keys[parent],
                            "label": "AKO",
                            "arrows": "to",
                        }
                    )
        class_iris = {cls.iri for cls in classes}
        if include_instances:
            for instance in self.all_instances():
                classes_of_instance = self.classes_of(instance)
                if not (set(classes_of_instance) & class_iris):
                    continue
                key = str(instance).rsplit("#", 1)[-1]
                nodes.append(
                    {
                        "id": key,
                        "label": self.store.label(instance),
                        "kind": "instance",
                        "shape": "dot",
                        "color": "#F2E6FF",
                    }
                )
                for cls in classes_of_instance:
                    if cls in class_keys:
                        edges.append(
                            {
                                "source": key,
                                "target": class_keys[cls],
                                "label": "экземпляр",
                                "dashes": True,
                                "arrows": "to",
                            }
                        )
        # связи-свойства между экземплярами
        shown_ids = {node["id"] for node in nodes}
        for instance in self.all_instances():
            key = str(instance).rsplit("#", 1)[-1]
            if key not in shown_ids:
                continue
            for cls in self.classes_of(instance):
                for slot in self.slots_of(cls):
                    if slot.kind != "object":
                        continue
                    for target in self.store.frames.objects(instance, slot.iri):
                        if not isinstance(target, URIRef):
                            continue
                        target_key = str(target).rsplit("#", 1)[-1]
                        if target_key in shown_ids:
                            edges.append(
                                {
                                    "source": key,
                                    "target": target_key,
                                    "label": slot.label,
                                    "arrows": "to",
                                    "color": "#888888",
                                }
                            )
        return {"nodes": nodes, "edges": edges}
