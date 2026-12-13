"""Исполнение фрейм-сценария по шагам.

Сценарий, его сцены и переходы лежат в графе знаний как экземпляры классов
Scenario и Scene.  При запуске создаётся фрейм-экземпляр сценария, который
заполняется по ходу исполнения.  На каждом шаге пересчитываются правила
сферы применения сцены, и переход выбирает сработавшее правило.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from rdflib import Literal, URIRef
from rdflib.namespace import RDF, RDFS

from .config import SG


@dataclass
class StepResult:
    scene: URIRef
    scene_label: str
    precondition_ok: bool | None
    fired: list[str] = field(default_factory=list)
    transition_rule: str | None = None
    next_scene: URIRef | None = None
    next_label: str = ""
    question: dict | None = None
    finished: bool = False
    status: str = "running"
    log: list[str] = field(default_factory=list)
    added: list[tuple[str, str, str]] = field(default_factory=list)


class ScenarioRunner:
    def __init__(self, store: Any, app: Any) -> None:
        self.store = store
        self.app = app
        #: рекомендации, выданные правилами в ходе прогона
        self.recommendations: dict[URIRef, list[dict]] = {}

    # ==================================================================
    # Чтение сценариев
    # ==================================================================
    def scenarios(self) -> list[URIRef]:
        return sorted(
            (URIRef(str(s)) for s in self.store.scenarios.subjects(RDF.type, SG.Scenario)),
            key=lambda s: self.store.label(s),
        )

    def scenes(self, scenario: URIRef) -> list[URIRef]:
        """Все сцены сценария, упорядоченные по номеру."""
        found: dict[URIRef, int] = {}

        def walk(scene: URIRef, depth: int = 0) -> None:
            if scene in found or depth > 30:
                return
            number = self.store.one(scene, SG.sceneNumber, Literal(100))
            found[scene] = int(number)
            for nxt in self.store.scenarios.objects(scene, SG.nextScene):
                walk(URIRef(str(nxt)), depth + 1)
            for transition in self.store.scenarios.objects(scene, SG.transition):
                for nxt in self.store.scenarios.objects(transition, SG.toScene):
                    walk(URIRef(str(nxt)), depth + 1)
            for nxt in self.store.scenarios.objects(scene, SG.fallbackScene):
                walk(URIRef(str(nxt)), depth + 1)

        for first in self.store.scenarios.objects(scenario, SG.firstScene):
            walk(URIRef(str(first)))
        return sorted(found, key=lambda s: (found[s], self.store.label(s)))

    def transitions(self, scene: URIRef) -> list[dict]:
        result: list[dict] = []
        for transition in self.store.scenarios.objects(scene, SG.transition):
            rule = self.store.one(transition, SG.byRule)
            target = self.store.one(transition, SG.toScene)
            if target is None:
                continue
            priority = 0
            if rule is not None:
                priority = int(self.store.one(rule, SG.priority, Literal(0)))
            result.append(
                {
                    "rule": URIRef(str(rule)) if rule else None,
                    "rule_id": self.store.label(rule) if rule else "",
                    "target": URIRef(str(target)),
                    "priority": priority,
                }
            )
        return sorted(result, key=lambda t: -t["priority"])

    # ==================================================================
    # Запуск и шаги
    # ==================================================================
    def start(self, scenario: URIRef, author: str = "оператор") -> URIRef:
        graph = self.store.frames
        run = SG[f"RUN-{uuid.uuid4().hex[:6]}"]
        self.recommendations[run] = []
        first = self.store.one(scenario, SG.firstScene)
        graph.add((run, RDF.type, SG.ScenarioRun))
        graph.add(
            (
                run,
                RDFS.label,
                Literal(
                    f"Прогон сценария «{self.store.label(scenario)}»", lang="ru"
                ),
            )
        )
        graph.add((run, SG.runScenario, scenario))
        graph.add((run, SG.currentScene, first))
        graph.add((run, SG.stepCount, Literal(0)))
        graph.add((run, SG.runState, Literal("running")))
        graph.add(
            (run, SG.runStartedAt, Literal(datetime.now().strftime("%H:%M:%S")))
        )
        graph.add((run, SG.created, Literal(datetime.now().strftime("%Y-%m-%d"))))
        graph.add((run, SG.lastModifiedBy, Literal(author)))
        self.store.save("frames")
        self.app.journal.add(
            "Сценарий",
            f"Запущен сценарий «{self.store.label(scenario)}»",
            f"первая сцена: {self.store.label(first)}",
        )
        return run

    def run_info(self, run: URIRef) -> dict:
        scene = self.store.one(run, SG.currentScene)
        return {
            "current": URIRef(str(scene)) if scene else None,
            "current_label": self.store.label(scene) if scene else "—",
            "state": str(self.store.one(run, SG.runState, Literal("—"))),
            "steps": int(self.store.one(run, SG.stepCount, Literal(0))),
            "last_rule": self.store.one(run, SG.lastRule),
            "log": [
                str(entry)
                for entry in self.store.frames.objects(run, SG.sceneLog)
            ],
        }

    def precondition(self, scene: URIRef) -> bool | None:
        query = self.store.one(scene, SG.preconditionQuery)
        if not query:
            return None
        try:
            return self.store.ask(str(query))
        except Exception:  # noqa: BLE001 - некорректный запрос показываем как None
            return None

    def step(self, run: URIRef) -> StepResult:
        scene = self.store.one(run, SG.currentScene)
        if scene is None:
            return StepResult(
                scene=SG.Frame, scene_label="—", precondition_ok=None, finished=True
            )
        scene = URIRef(str(scene))
        label = self.store.label(scene)

        result = StepResult(
            scene=scene,
            scene_label=label,
            precondition_ok=None,
            log=[f"Сцена {self.store.one(scene, SG.sceneNumber, '—')} «{label}»"],
        )

        # 1. Диалог: слот, значение которого берётся у пользователя
        question_slot = self.store.one(scene, SG.dialogSlot)
        target = self.store.one(scene, SG.dialogTarget)
        question_text = self.store.one(scene, SG.dialogQuestion)
        if question_slot is not None and target is not None and question_text:
            if not list(self.store.frames.objects(target, question_slot)):
                condition = self.precondition(scene)
                result.precondition_ok = condition
                result.log.insert(
                    1, f"предусловие: {'выполнено' if condition else 'не выполнено'}"
                )
                result.question = {
                    "question": str(question_text),
                    "slot": URIRef(str(question_slot)),
                    "slot_label": self.store.label(question_slot),
                    "target": URIRef(str(target)),
                    "target_label": self.store.label(target),
                }
                result.status = "waiting_input"
                self._record(run, "waiting_input", None, None, result.log)
                return result

        # 2. Пересчитать правила сферы применения сцены
        engine_result = self.app.engine.run_forward(
            scope=scene, trace_name=f"scenario_{str(scene).rsplit('#', 1)[-1]}", save=False
        )
        result.fired = list(dict.fromkeys(engine_result.fired))
        result.added = list(engine_result.conclusions)
        if engine_result.recommendations:
            self.recommendations.setdefault(run, []).extend(
                engine_result.recommendations
            )
        if result.fired:
            result.log.append(f"сработали правила: {', '.join(result.fired)}")
        else:
            applicable_now = [
                rule.rule_id
                for rule in self.app.engine.rules_for_scope(scene)
                if self.app.engine.applicable(rule)
            ]
            if applicable_now:
                result.log.append(
                    "условия правил уже выполнены ранее: "
                    + ", ".join(applicable_now)
                )
            else:
                result.log.append("применимых правил в сцене нет")

        # предусловие проверяется после пересчёта правил сцены: часть условий
        # заполняется демонами и продукциями этого же шага
        precondition = self.precondition(scene)
        result.precondition_ok = precondition
        result.log.insert(
            1, f"предусловие: {'выполнено' if precondition else 'не выполнено'}"
        )

        # 3. Выбрать переход: правило с большим приоритетом, затем nextScene.
        #    Правило считается выбравшим ветвь, если оно сработало на этом шаге
        #    или его условие выполняется (заключение могло быть выведено демоном).
        applicable: set[str] = set()
        for rule in self.app.engine.rules_for_scope(scene):
            if self.app.engine.applicable(rule):
                applicable.add(rule.rule_id)
        next_scene: URIRef | None = None
        for transition in self.transitions(scene):
            rule_id = transition["rule_id"]
            if rule_id and (rule_id in result.fired or rule_id in applicable):
                next_scene = transition["target"]
                result.transition_rule = rule_id
                how = "сработало" if rule_id in result.fired else "условие выполнено"
                result.log.append(
                    f"переход в «{self.store.label(next_scene)}» "
                    f"выбрало правило {rule_id} ({how})"
                )
                break
        if next_scene is None:
            plain = self.store.one(scene, SG.nextScene)
            if plain is not None:
                next_scene = URIRef(str(plain))
                result.log.append(
                    f"переход в «{self.store.label(next_scene)}» задан слотом «следующая сцена»"
                )
        if next_scene is None:
            fallback = self.store.one(scene, SG.fallbackScene)
            if fallback is not None and precondition is False:
                next_scene = URIRef(str(fallback))
                result.log.append(
                    f"предусловие не выполнено, переход в «{self.store.label(next_scene)}»"
                )
        if next_scene is None:
            result.finished = True
            result.status = "finished"
            result.log.append("сценарий завершён")
            self._record(run, "finished", scene, None, result.log)
            self.app.journal.add(
                "Сценарий", f"Сценарий завершён на сцене «{label}»", " "
            )
            return result

        element = self.store.one(scene, SG.actionText)
        if element:
            result.log.append(f"действие: {element}")
        result.next_scene = next_scene
        result.next_label = self.store.label(next_scene)
        self._record(run, "running", scene, next_scene, result.log, result.transition_rule)
        return result

    def answer(self, run: URIRef, value: str, author: str = "пользователь") -> StepResult:
        """Ответить на вопрос сцены и продолжить исполнение."""
        info = self.run_info(run)
        scene = info["current"]
        if scene is None:
            return StepResult(scene=SG.Frame, scene_label="—", precondition_ok=None, finished=True)
        slot = self.store.one(scene, SG.dialogSlot)
        target = self.store.one(scene, SG.dialogTarget)
        if slot is None or target is None:
            return self.step(run)
        ok, messages = self.app.frames.set_slot(URIRef(str(target)), URIRef(str(slot)), value, author)
        self.app.journal.add(
            "Сценарий",
            f"Ответ на вопрос сцены «{self.store.label(scene)}»",
            f"{self.store.label(target)} → {self.store.label(slot)} = {value}; "
            + ("сохранено" if ok else f"SHACL: {'; '.join(messages)}"),
            status="ok" if ok else "error",
        )
        return self.step(run)

    def _record(
        self,
        run: URIRef,
        state: str,
        scene: URIRef | None,
        next_scene: URIRef | None,
        log: list[str],
        rule: str | None = None,
    ) -> None:
        graph = self.store.frames
        steps = int(self.store.one(run, SG.stepCount, Literal(0))) + 1
        graph.remove((run, SG.stepCount, None))
        graph.add((run, SG.stepCount, Literal(steps)))
        graph.remove((run, SG.runState, None))
        graph.add((run, SG.runState, Literal(state)))
        if scene is not None:
            graph.add((run, SG.visitedScene, scene))
        if rule:
            graph.remove((run, SG.lastRule, None))
            rule_iri = next(
                (r for r in self.store.rules.subjects(SG.ruleId, Literal(rule))), None
            )
            if rule_iri is not None:
                graph.add((run, SG.lastRule, rule_iri))
        if next_scene is not None:
            graph.remove((run, SG.currentScene, None))
            graph.add((run, SG.currentScene, next_scene))
        graph.add(
            (
                run,
                SG.sceneLog,
                Literal(f"[{datetime.now():%H:%M:%S}] " + " | ".join(log), lang="ru"),
            )
        )
        self.store.save("frames")

    def reset(self, run: URIRef) -> None:
        """Сбросить прогон: удалить экземпляр сценария и журнал шагов."""
        graph = self.store.frames
        for triple in list(graph.triples((run, None, None))):
            graph.remove(triple)
        for triple in list(graph.triples((None, None, run))):
            graph.remove(triple)
        self.recommendations.pop(run, None)
        self.store.save("frames")
        self.app.journal.add(
            "Сценарий", f"Прогон {self.store.label(run)} сброшен", " "
        )

    def run_to_end(self, run: URIRef, limit: int = 25) -> list[StepResult]:
        results: list[StepResult] = []
        for _ in range(limit):
            result = self.step(run)
            results.append(result)
            if result.finished or result.question is not None:
                break
        return results
