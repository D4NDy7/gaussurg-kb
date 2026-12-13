"""Сценарий: состав сцен, пошаговое исполнение, переход по правилу, диалог."""
from __future__ import annotations

from rdflib import Literal, URIRef

from gaussurg.config import SG


def _scenario(app, label: str = "Сквозной прогон эксперимента"):
    for scenario in app.scenario.scenarios():
        if app.store.label(scenario) == label:
            return scenario
    raise AssertionError(f"сценарий «{label}» не найден")


def test_scenario_has_required_scenes(app):
    scenario = _scenario(app)
    scenes = app.scenario.scenes(scenario)
    assert len(scenes) >= 5
    atypical = [
        scene
        for scene in scenes
        if str(app.store.one(scene, SG.atypicalScene, Literal(False))).lower() == "true"
    ]
    assert atypical, "должна быть хотя бы одна нетипичная сцена"
    for scene in scenes[:5]:
        assert app.store.one(scene, SG.preconditionQuery)
        assert app.store.one(scene, SG.actionText)


def test_step_by_step_execution_and_rule_transition(app):
    scenario = _scenario(app)
    app.reset_derived()
    run = app.scenario.start(scenario)
    labels = []
    transition_rule = None
    for _ in range(20):
        result = app.scenario.step(run)
        labels.append(result.scene_label)
        if result.transition_rule:
            transition_rule = result.transition_rule
        if result.finished or result.question:
            break
    assert len(labels) >= 5
    assert transition_rule, "ветвление должно выбираться правилом"
    info = app.scenario.run_info(run)
    assert info["state"] in {"finished", "waiting_input", "running"}
    assert info["log"], "журнал шагов должен заполняться"
    assert info["steps"] >= 5


def test_happy_path_reaches_supervisor_review(app):
    # улучшаем кандидата: прирост больше min_delta, правило R14 ведёт в сцену 8;
    # признак утверждения убираем, чтобы сцена задала вопрос
    app.set_slot(SG["MODEL-v3"], SG.modelPsnr, "22.9")
    # вопрос сцены 8 относится к версии v2: убираем её признак утверждения
    app.store.frames.remove((SG["MODEL-v2"], SG.supervisorApproved, None))
    app.store.save("frames")
    run = app.scenario.start(_scenario(app))
    node = None
    for _ in range(20):
        result = app.scenario.step(run)
        if result.question is not None:
            node = result.scene_label
            break
        if result.finished:
            break
    assert node is not None, "сцена сверки должна задать вопрос о утверждении"
    result = app.scenario.answer(run, "true")
    assert result.added is not None
    assert app.store.one(SG["MODEL-v3"], SG.supervisorApproved) is not None


def test_scenario_run_frames_are_stored_in_graph(app):
    scenario = _scenario(app)
    run = app.scenario.start(scenario)
    app.scenario.step(run)
    assert (run, SG.runScenario, scenario) in app.store.frames
    assert app.store.one(run, SG.currentScene) is not None
    assert int(app.store.one(run, SG.stepCount, Literal(0))) == 1
    app.scenario.reset(run)
    assert (run, SG.runScenario, scenario) not in app.store.frames


def test_precondition_is_evaluated(app):
    scenario = _scenario(app)
    scenes = app.scenario.scenes(scenario)
    scene = next(
        s for s in scenes if str(app.store.one(s, SG.sceneNumber)) == "8"
    )
    assert app.scenario.precondition(scene) is True
    app.set_slot(SG["MODEL-v2"], SG.promoted, "false")
    assert app.scenario.precondition(scene) is False

def test_clinical_scenario_branches_and_dialog(app):
    scenario = _scenario(app, "Реконструкция и клиническая приёмка кейса")
    app.reset_derived()
    run = app.scenario.start(scenario)
    labels: list[str] = []
    asked = False
    for _ in range(20):
        result = app.scenario.step(run)
        labels.append(result.scene_label)
        if result.question is not None:
            asked = True
            result = app.scenario.answer(run, "true")
        if result.finished:
            break
    assert asked, "сцена приёмки должна задать вопрос хирургу"
    assert len(labels) >= 6
    assert app.store.one(SG["CASE-114"], SG.surgeonApproved) is not None
    assert app.store.one(SG["CASE-114"], SG.clinicalFit) == SG.FitForReview
    assert app.store.one(SG["VIEW-01"], SG.viewStatus) == SG.ViewAccepted


def test_clinical_conflict_prefers_depth_error(app):
    # ошибка глубины 2.6 мм при двух принятых ракурсах: R32 и R33 конфликтуют
    app.set_slot(SG["EVAL-FULL"], SG.depthErrorMm, "2.6")
    app.reset_derived()
    result = app.engine.run_forward(trace_name="clinical_conflict")
    conflicts = [
        cycle
        for cycle in result.cycles
        for conflict in cycle.conflicts
        if conflict["predicate"] == "clinicalFit"
    ]
    assert conflicts, "R32 и R33 должны конфликтовать по клинической пригодности"
    values = {
        app.store.label(v)
        for v in app.store.frames.objects(SG["CASE-114"], SG.clinicalFit)
    }
    assert values == {"кейс не пригоден"}
