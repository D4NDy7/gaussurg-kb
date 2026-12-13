"""Фреймовая модель: наследование, SHACL, демоны, ризонер, запросы."""
from __future__ import annotations

from rdflib import Literal, URIRef

from gaussurg.config import SG


def test_frame_card_contains_pointers_and_demons(app):
    rows = {row.slot: row for row in app.frames.frame_card(SG["TRAIN-FULL"])}
    iterations = rows["Итераций обучения"]
    assert iterations.value == "30000"
    assert iterations.pointer == "R"
    assert rows["Окружение стадии"].value == "freesurgs"
    # у слота-ссылки объявлен демон IF-REMOVED
    assert "IF-REMOVED" in rows["Потребляет артефакт"].demon


def test_inherited_slots_are_marked_with_ancestor(app):
    # у прототипа TrainStage нет собственного значения, оно наследуется от Stage
    rows = {row.slot: row for row in app.frames.frame_card(SG.TrainStage)}
    env = rows["Окружение стадии"]
    assert env.value == "mlops"
    assert "унаследовано" in env.origin
    assert env.pointer == "S"


def test_default_values_are_inherited_by_pointer(app):
    # убираем собственное значение, чтобы сработал указатель наследования
    app.store.frames.remove((SG["TRAIN-FULL"], SG.seed, None))
    value, origin, pointer = app.frames.slot_value(
        SG["TRAIN-FULL"],
        next(slot for slot in app.frames.slots_of(SG.TrainStage) if slot.key == "seed"),
    )
    assert pointer == "S"
    assert value == "6666"
    assert "унаследовано" in origin


def test_shacl_rejects_value_out_of_range(app):
    ok, messages = app.set_slot(SG["REG-FULL"], SG.minDelta, "2.5")
    assert not ok, "min_delta вне 0..1 должен быть отклонён"
    assert any("min_delta" in message or "0-1" in message for message in messages)
    assert float(app.store.one(SG["REG-FULL"], SG.minDelta)) == 0.01


def test_shacl_rejects_bad_instance(app):
    iri, messages = app.add_instance(
        SG.PrepareStage,
        "prepare без кадров",
        {SG.framesUsed: "4", SG.stageEnv: "mlops"},
    )
    assert iri is None
    assert any("8 кадров" in message for message in messages)


def test_if_added_demon_recomputes_fingerprint(app):
    before = str(app.store.one(SG["PREP-FULL"], SG.framesFingerprint))
    ok, _ = app.set_slot(SG["PREP-FULL"], SG.framesUsed, "48")
    assert ok
    after = str(app.store.one(SG["PREP-FULL"], SG.framesFingerprint))
    assert after != before


def test_if_added_demon_runs_inference(app):
    # запись PSNR запускает прямой вывод и создаёт заключения
    ok, messages = app.set_slot(SG["MODEL-v3"], SG.modelPsnr, "22.9")
    assert ok
    assert any("run_inference" in message for message in messages)


def test_if_needed_demon_computes_value_on_first_access(app):
    artifact = SG["METRICS-FULL"]
    assert not list(app.store.frames.objects(artifact, SG.expectedRecoveryS))
    rows = {row.slot: row for row in app.frames.frame_card(artifact)}
    value = rows["Ожидаемое время восстановления"].value
    assert value not in {"—", "не задано"}
    assert list(app.store.frames.objects(artifact, SG.expectedRecoveryS))


def test_reasoner_infers_instance_of_parent_class(app):
    inferred = app.infer_types()
    pairs = {(str(child), str(parent)) for child, parent in inferred}
    assert (str(SG["PREP-FULL"]), str(SG.Stage)) in pairs
    assert app.frames.is_instance_of(SG["TRAIN-FULL"], SG.Stage)


def test_frame_sparql_templates_return_rows(app):
    with_rows = 0
    for template in app.frames.query_templates():
        rows = app.store.select(template["sparql"])
        if rows:
            with_rows += 1
    assert with_rows >= 4, "большинство запросов к фреймам должны возвращать строки"


def test_delete_reports_dangling_references(app):
    report = app.frames.delete_frame(SG["CLIP-24-005"])
    assert report["incoming"], "на клип ссылается стадия prepare"
    notes = app.frames.run_if_removed(SG["CLIP-24-005"])
    assert notes, "IF-REMOVED должен найти зависимые данные"

def test_shacl_rejects_sparse_gaussian_field(app):
    ok, messages = app.set_slot(SG["FIELD-0114"], SG.gaussianCount, "500")
    assert not ok, "меньше 1000 примитивов должно отклоняться"
    assert any("1000" in message for message in messages)
    assert int(app.store.one(SG["FIELD-0114"], SG.gaussianCount)) == 420000

def test_frame_graph_branch_is_compact(app):
    full = app.frames.graph_data(include_instances=False)
    branch = app.frames.graph_data(include_instances=False, root=SG.Stage)
    assert branch["nodes"], "ветвь стадий не должна быть пустой"
    assert len(branch["nodes"]) < len(full["nodes"])
    labels = {node["label"] for node in branch["nodes"]}
    assert "Подготовка кадров" in labels
    assert "Версия модели" not in labels
