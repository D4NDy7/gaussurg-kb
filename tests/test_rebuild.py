"""Перестроение после добавления сущности: шаги раздела 11 задания."""
from __future__ import annotations

from rdflib import Literal, URIRef

from gaussurg.config import SG


def test_rebuild_returns_all_steps(app):
    reports = app.rebuild("тест")
    titles = [report.title for report in reports]
    assert any("SHACL" in title for title in titles)
    assert any("Ризонер" in title for title in titles)
    assert any("Прямой вывод" in title for title in titles)
    assert any("сценария" in title for title in titles)
    assert any("Сохранение" in title for title in titles)
    assert all(report.status in {"ok", "warn", "error"} for report in reports)


def test_add_vertex_creates_frames_and_mapping(app):
    concept, frame_cls = app.add_concept_with_frame(
        "Модуль отчётов", "system", "Готовит отчёт по эксперименту.", SG.C_MlopsContour
    )
    assert frame_cls is not None
    assert (frame_cls, URIRef("http://www.w3.org/2000/01/rdf-schema#subClassOf"), SG.MlopsContour) in app.store.frames
    assert (concept, SG.frame, frame_cls) in app.store.semantic
    assert (frame_cls, SG.semanticConcept, concept) in app.store.frames
    app.reload()
    assert app.store.one(concept, SG.frame) is not None


def test_new_instance_inherits_slots_and_defaults(app):
    iri, messages = app.add_instance(
        SG.TrainStage,
        "train эксперимента R26",
        {
            SG.stageEnv: "freesurgs",
            SG.iterations: "20000",
            SG.requiresGpu: "true",
            SG.previousStage: str(SG["CONV-FULL"]),
        },
    )
    assert iri is not None, messages
    rows = {row.slot: row for row in app.frames.frame_card(iri)}
    assert rows["Окружение стадии"].value == "freesurgs"
    # sh_degree и seed унаследованы по умолчанию от прототипа
    assert rows["Степень гармоник sh_degree"].value in {"3", "3.0"}
    assert rows["Зерно генератора"].value in {"6666", "6666.0"}
    # итерации пришли из формы, а не из умолчания
    assert rows["Итераций обучения"].value.startswith("20000")


def test_added_instance_triggers_inference_and_scenario_hint(app):
    app.reset_derived()
    iri, _ = app.add_instance(
        SG.ModelVersion,
        "Версия v4",
        {
            SG.versionNumber: "4",
            SG.championBefore: "2",
            SG.modelPsnr: "23.4",
            SG.promoted: "false",
            SG.promotionReason: "кандидат лучше чемпиона",
            SG.supervisorApproved: "false",
        },
    )
    assert iri is not None
    reports = app.rebuild("добавлена версия v4")
    assert reports
    decision = app.store.frames.objects(iri, SG.promotionDecision)
    assert decision, "политика продвижения должна вынести решение по новой версии"
    assert str(next(iter(decision))) == str(SG.DecisionPromote)


def test_mismatches_report_lists_problems(app):
    problems = app.mismatches()
    assert isinstance(problems, list)
    # у всех правил источник указан, поэтому «правило без источника» быть не должно
    assert not [p for p in problems if p["kind"] == "правило без источника"]


def test_journal_and_files_are_updated(app):
    app.add_concept("Понятие для журнала", "goal", "Проверка журнала.")
    assert app.journal.entries
    assert any(entry.category == "Семантическая сеть" for entry in app.journal.entries)
