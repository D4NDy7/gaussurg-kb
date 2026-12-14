"""Фасад приложения: связывает хранилище, две модели, вывод и сценарии.

Здесь же реализован порядок перестроения из раздела 11 задания: любое
добавление или изменение проходит проверку, пересчёт сети, ризонер,
демоны, повторный вывод и пересчёт исполняемого сценария, а панель
«Что изменилось» получает по шагу отчёт.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from rdflib import Literal, URIRef
from rdflib.namespace import RDF, RDFS

from .changelog import ChangeLog
from .config import DEFAULT_KB_AUTHOR, GRAPH_FILES, GROUPS, LOG_DIR, SG
from .frames import FrameModel, FrameModelError
from .procedures import PROCEDURES
from .rules import InferenceEngine, InferenceError
from .scenario import ScenarioRunner
from .semnet import SemanticNetwork
from .store import KnowledgeStore

#: Слоты, которые выводятся правилами и могут быть пересчитаны заново
DERIVED_SLOTS = [
    SG.stageStatus,
    SG.contractReady,
    SG.metricsReady,
    SG.gridWarning,
    SG.evalGridEnough,
    SG.promotionDecision,
    SG.reportStatus,
    SG.runStatus,
    SG.cacheClass,
    SG.fieldStatus,
    SG.poseStatus,
    SG.viewStatus,
    SG.clinicalFit,
]


@dataclass
class StepReport:
    number: int
    title: str
    status: str  # ok | warn | error
    detail: str = ""
    triples: list[tuple[str, str, str]] = field(default_factory=list)

    def as_row(self) -> dict:
        return {
            "Шаг": self.number,
            "Что сделано": self.title,
            "Результат": self.status,
            "Подробности": self.detail,
        }


class KnowledgeApp:
    def __init__(
        self,
        kb_dir: Path | str | None = None,
        auto_save: bool = True,
        author: str = DEFAULT_KB_AUTHOR,
    ) -> None:
        self.author = author
        self.journal = ChangeLog(LOG_DIR)
        self.store = KnowledgeStore(kb_dir, LOG_DIR, auto_save, self.journal)
        self.procedures = dict(PROCEDURES)
        self.semnet = SemanticNetwork(self.store)
        self.frames = FrameModel(self.store, self)
        self.engine = InferenceEngine(self.store, self)
        self.scenario = ScenarioRunner(self.store, self)
        self._inference_depth = 0
        self.last_rebuild: list[StepReport] = []
        # при старте вывод пересчитывается в памяти, чтобы экраны сразу показывали
        # выведенные статусы; в файлы при этом ничего не пишется
        try:
            self.engine.run_forward(save=False, trace_name="startup")
        except Exception:  # noqa: BLE001 - база может быть ещё неполной
            pass

    # ==================================================================
    # Перезагрузка и сохранение
    # ==================================================================
    def reload(self) -> None:
        self.journal.clear()
        self.store.load()
        self.semnet = SemanticNetwork(self.store)
        self.frames = FrameModel(self.store, self)
        self.engine = InferenceEngine(self.store, self)
        self.scenario = ScenarioRunner(self.store, self)

    def save_all(self) -> None:
        self.store.save_all()

    def stats(self) -> dict:
        return {
            "графов": len(self.store.stats()),
            "триплетов": sum(self.store.stats().values()),
            "понятий": len(self.semnet.concepts()),
            "связей": len(self.semnet.links()),
            "правил": len(self.engine.rules()),
            "фреймов": len(self.frames.all_instances()),
            "сценариев": len(self.scenario.scenarios()),
        }

    # ==================================================================
    # Семантическая сеть: добавление вершины и связи
    # ==================================================================
    def add_concept(
        self,
        label: str,
        group: str,
        definition: str = "",
        parent: URIRef | None = None,
    ) -> URIRef:
        if not label.strip():
            raise ValueError("Не задано имя понятия")
        if group not in GROUPS:
            raise ValueError(f"неизвестная группа понятия: {group}")
        iri = self.semnet_concept_iri(label)
        graph = self.store.semantic
        graph.add((iri, RDF.type, SG.Concept))
        graph.add((iri, RDFS.label, Literal(label, lang="ru")))
        graph.add((iri, SG.conceptGroup, Literal(group)))
        if definition:
            graph.add(
                (
                    iri,
                    URIRef("http://www.w3.org/2004/02/skos/core#definition"),
                    Literal(definition, lang="ru"),
                )
            )
        if parent is not None:
            graph.add((iri, SG.isA, parent))
        self.store.save("semantic")
        self.journal.add(
            "Семантическая сеть",
            f"Добавлено понятие «{label}»",
            f"группа: {GROUPS[group]}; родитель: {self.store.label(parent) if parent else '—'}",
            triples=[(iri, RDF.type, SG.Concept)],
        )
        return iri

    def semnet_concept_iri(self, label: str) -> URIRef:
        base = self.frames.new_iri(label, "C")
        candidate = URIRef(str(base).replace("#C-", "#C_"))
        return candidate

    def check_relation(
        self, source: URIRef, relation: URIRef, target: URIRef
    ) -> list[str]:
        """Проверить связь по словарю отношений до её добавления."""
        problems: list[str] = []
        spec = self.semnet.relation(relation)
        if spec is None:
            return [f"отношение {self.store.label(relation)} отсутствует в словаре"]
        source_concept = self.semnet.concept(source)
        target_concept = self.semnet.concept(target)
        if spec.domain_groups and source_concept.group not in spec.domain_groups:
            problems.append(
                f"«{spec.label}» не может начинаться в группе "
                f"«{source_concept.group_title}»"
            )
        if spec.range_kind == "literal":
            problems.append(f"«{spec.label}» ведёт к литералу, а не к понятию")
        elif spec.range_groups and target_concept.group not in spec.range_groups:
            problems.append(
                f"«{spec.label}» не может вести в группу "
                f"«{target_concept.group_title}»"
            )
        return problems

    def add_relation(
        self, source: URIRef, relation: URIRef, target: URIRef
    ) -> tuple[bool, list[str]]:
        problems = self.check_relation(source, relation, target)
        if problems:
            self.journal.add(
                "Семантическая сеть",
                "Связь отклонена словарём отношений",
                "; ".join(problems),
                status="error",
            )
            return False, problems
        if (source, relation, target) in self.store.semantic:
            return True, ["связь уже существует"]
        self.store.semantic.add((source, relation, target))
        self.store.save("semantic")
        self.journal.add(
            "Семантическая сеть",
            f"Добавлена связь «{self.store.label(relation)}»",
            f"{self.store.label(source)} → {self.store.label(target)}",
            triples=[(source, relation, target)],
        )
        return True, []

    def add_concept_with_frame(
        self, label: str, group: str, definition: str, parent: URIRef | None
    ) -> tuple[URIRef, URIRef | None]:
        """Добавить вершину и, если нужно, соответствующий фрейм-прототип."""
        concept = self.add_concept(label, group, definition, parent)
        frame_cls = None
        if group in {"role", "physical", "system", "information", "process"}:
            # если у родительского понятия уже есть фрейм, новый класс встаёт
            # под него, иначе — под корневой класс своей группы
            frame_parent = None
            if parent is not None:
                linked = self.store.one(parent, SG.frame)
                if linked is not None:
                    frame_parent = URIRef(str(linked))
            if frame_parent is None:
                frame_parent = {
                    "role": SG.ParticipantRole,
                    "physical": SG.PhysicalDevice,
                    "system": SG.SystemModule,
                    "information": SG.Artifact,
                    "process": SG.Stage,
                }[group]
            frame_cls = self.frames.create_class(label, frame_parent, self.author)
            self.store.semantic.add((concept, SG.frame, frame_cls))
            self.store.frames.add((frame_cls, SG.semanticConcept, concept))
            self.store.save("frames")
            self.store.save("semantic")
            self.journal.add(
                "Фреймовая модель",
                f"Создан фрейм-прототип «{label}»",
                f"AKO → {self.store.label(frame_parent)}",
            )
        return concept, frame_cls

    def delete_concept(self, concept: URIRef) -> dict:
        """Удалить вершину сети, её фрейм-прототип и все ссылки на них."""
        label = self.store.label(concept)
        linked = self.store.one(concept, SG.frame)
        frame_cls = URIRef(str(linked)) if linked is not None else None
        incoming = self.store.dangling_references(concept)
        if frame_cls is not None:
            self.frames.run_if_removed(frame_cls)

        removed = 0
        for graph_name in GRAPH_FILES:
            graph = self.store.graph(graph_name)
            nodes = [concept] if frame_cls is None else [concept, frame_cls]
            for node in nodes:
                for triple in list(graph.triples((node, None, None))):
                    graph.remove(triple)
                    removed += 1
                for triple in list(graph.triples((None, None, node))):
                    graph.remove(triple)
                    removed += 1
        self.store.save()

        detail = f"удалено триплетов: {removed}"
        if frame_cls is not None:
            detail += f"; вместе с фреймом-прототипом «{self.store.label(frame_cls)}»"
        self.journal.add(
            "Семантическая сеть",
            f"Удалена вершина «{label}»",
            detail,
            status="warn",
            triples=incoming[:8],
        )
        return {
            "concept": concept,
            "label": label,
            "frame": frame_cls,
            "incoming": incoming,
            "removed": removed,
        }

    # ==================================================================
    # Фреймы
    # ==================================================================
    def add_instance(
        self, cls: URIRef, label: str, values: dict[URIRef, str]
    ) -> tuple[URIRef | None, list[str]]:
        iri, messages = self.frames.create_instance(cls, label, values, self.author)
        if iri is None:
            self.journal.add(
                "Фреймовая модель",
                f"Экземпляр «{label}» отклонён формой SHACL",
                "; ".join(messages),
                status="error",
            )
            return None, messages
        self.journal.add(
            "Фреймовая модель",
            f"Создан фрейм-экземпляр «{label}»",
            f"класс: {self.store.label(cls)}; слотов заполнено: {len(values)}",
        )
        return iri, messages

    def set_slot(
        self, frame: URIRef, slot: URIRef, value: str
    ) -> tuple[bool, list[str]]:
        ok, messages = self.frames.set_slot(frame, slot, value, self.author)
        self.journal.add(
            "Фреймовая модель",
            f"Изменён слот «{self.store.label(slot)}»",
            f"фрейм «{self.store.label(frame)}» = {value}; "
            + ("сохранено" if ok else "отклонено: " + "; ".join(messages)),
            status="ok" if ok else "error",
        )
        return ok, messages

    def delete_frame(self, frame: URIRef, cascade: bool = False) -> dict:
        report = self.frames.delete_frame(frame)
        self.frames.run_if_removed(frame)
        notes = self.frames.remove_frame(frame, cascade=cascade)
        self.journal.add(
            "Фреймовая модель",
            f"Удалён фрейм «{self.store.label(frame)}»",
            f"висячих ссылок: {len(report['incoming'])}; " + "; ".join(notes),
            status="warn",
            triples=report["incoming"][:8],
        )
        return report

    def infer_types(self) -> list[tuple[URIRef, URIRef]]:
        inferred = self.frames.infer_types()
        self.journal.add(
            "Ризонер",
            "Пересчитана принадлежность экземпляров классам",
            f"новых фактов: {len(inferred)}",
            triples=[(s, RDF.type, c) for s, c in inferred[:10]],
        )
        return inferred

    # ==================================================================
    # Продукции
    # ==================================================================
    def run_forward(self, scope: URIRef | None = None, trace_name: str = "forward"):
        result = self.engine.run_forward(
            scope=scope, trace_name=trace_name, save=True
        )
        self.journal.add(
            "Прямой вывод",
            f"Прямой вывод: сработало правил {len(result.fired)}",
            ", ".join(dict.fromkeys(result.fired)) or "применимых правил нет",
        )
        return result

    def add_rule(self, **kwargs: Any):
        rule = self.engine.add_rule(author=self.author, **kwargs)
        self.journal.add(
            "Правила",
            f"Добавлено правило {rule.rule_id}",
            rule.rule_text,
        )
        return rule

    def reset_derived(self) -> int:
        """Удалить выведенные значения слотов, чтобы вывод пересчитался заново."""
        removed = 0
        graph = self.store.frames
        for slot in DERIVED_SLOTS:
            for triple in list(graph.triples((None, slot, None))):
                graph.remove(triple)
                removed += 1
        self.store.save("frames")
        self.journal.add(
            "Вывод",
            "Выведенные значения сброшены",
            f"удалено триплетов: {removed}; следующий запуск вывода пересчитает их",
            status="warn",
        )
        return removed

    # ==================================================================
    # Перестроение после изменения (раздел 11 задания)
    # ==================================================================
    def rebuild(self, reason: str) -> list[StepReport]:
        reports: list[StepReport] = []
        number = 1

        conforms, messages, _ = self.frames.validate()
        reports.append(
            StepReport(
                number,
                "Проверка SHACL",
                "ok" if conforms else "error",
                "нарушений нет"
                if conforms
                else "; ".join(messages[:4]),
            )
        )
        number += 1

        inferred = self.infer_types()
        reports.append(
            StepReport(
                number,
                "Ризонер owlrl",
                "ok",
                f"добавлено выводов о классах: {len(inferred)}",
                [(str(s), "a", str(c)) for s, c in inferred[:8]],
            )
        )
        number += 1

        result = self.engine.run_forward(trace_name="rebuild", save=True)
        reports.append(
            StepReport(
                number,
                "Прямой вывод по продукциям",
                "ok",
                f"сработало правил: {len(result.fired)}; новых заключений: {len(result.conclusions)}",
                [
                    (s, p, o)
                    for s, p, o in result.conclusions[:10]
                ],
            )
        )
        number += 1

        reports.append(self._scenario_step_report(number))
        number += 1

        self.store.save_all()
        reports.append(
            StepReport(
                number,
                "Сохранение базы знаний",
                "ok",
                "изменения сброшены в файлы Turtle",
            )
        )
        self.last_rebuild = reports
        self.journal.add(
            "Перестроение",
            f"Перестроение после изменения: {reason}",
            f"шагов пройдено: {len(reports)}",
        )
        return reports

    def _scenario_step_report(self, number: int) -> StepReport:
        runs = [
            URIRef(str(run))
            for run in self.store.frames.subjects(RDF.type, SG.ScenarioRun)
            if str(self.store.one(run, SG.runState, Literal(""))) == "running"
        ]
        if not runs:
            return StepReport(
                number,
                "Пересчёт сценария",
                "ok",
                "исполняемых сценариев нет",
            )
        details: list[str] = []
        for run in runs:
            info = self.scenario.run_info(run)
            scene = info["current"]
            if scene is None:
                continue
            transitions = self.scenario.transitions(scene)
            details.append(
                f"«{self.store.label(run)}»: текущая сцена «{info['current_label']}», "
                f"вариантов перехода {len(transitions)}"
            )
        return StepReport(
            number,
            "Пересчёт сценария",
            "ok",
            "; ".join(details) or "активных переходов нет",
        )

    # ==================================================================
    # Совместимость моделей
    # ==================================================================
    def mismatches(self) -> list[dict]:
        """Фреймы без вершины сети и правила без источника требования.

        Абстрактные промежуточные классы (нет экземпляров, но есть потомки)
        не считаются расхождением: они вводятся только для иерархии AKO.
        """
        issues: list[dict] = []
        semantic_concepts = {c.iri for c in self.semnet.concepts()}
        classes = self.frames.frame_classes()
        has_children = {
            parent
            for cls in classes
            for parent in cls.parents
        }
        for cls in classes:
            linked = self.store.one(cls.iri, SG.semanticConcept)
            is_abstract = (
                not self.frames.instances_of(cls.iri, include_subclasses=False)
                and cls.iri in has_children
            )
            if linked is None:
                if is_abstract:
                    continue
                issues.append(
                    {
                        "kind": "фрейм без вершины",
                        "subject": cls.label,
                        "detail": "у фрейма-прототипа нет ссылки sg:semanticConcept",
                    }
                )
            elif linked not in semantic_concepts:
                issues.append(
                    {
                        "kind": "фрейм без вершины",
                        "subject": cls.label,
                        "detail": "ссылка ведёт на несуществующее понятие",
                    }
                )
        for rule in self.engine.rules(only_active=False):
            if rule.source is None:
                issues.append(
                    {
                        "kind": "правило без источника",
                        "subject": rule.rule_id,
                        "detail": "не указана вершина группы «бизнес-правила»",
                    }
                )
            elif rule.source not in semantic_concepts:
                issues.append(
                    {
                        "kind": "правило без источника",
                        "subject": rule.rule_id,
                        "detail": "источник отсутствует в семантической сети",
                    }
                )
        return issues

    # ==================================================================
    # Диагностика
    # ==================================================================
    def export_journal(self, path: Path | None = None) -> Path:
        target = path or (LOG_DIR / "journal.txt")
        return self.journal.dump(target)

    def new_scenario_run(self, scenario: URIRef) -> URIRef:
        return self.scenario.start(scenario, self.author)
