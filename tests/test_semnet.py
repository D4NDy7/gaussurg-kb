"""Семантическая сеть: наследование свойств, поиск пути, запросы, ошибки."""
from __future__ import annotations

from rdflib import Literal

from gaussurg.config import SG


def test_describe_shows_inherited_properties(app):
    info = app.semnet.describe(SG.C_PrepareStage)
    inherited = {(row["predicate"], row["from"]) for row in info["inherited"]}
    assert inherited, "у стадии должны быть унаследованные свойства"
    assert ("имеет свойство", "Стадия пайплайна") in inherited
    assert ("предшествует", "Стадия пайплайна") not in inherited
    own = {row["predicate"] for row in info["own"]}
    assert "является" in own


def test_bfs_finds_shorter_path_than_dfs(app):
    bfs = app.semnet.find_path(SG.C_Investigator, SG.C_ModelVersion, "bfs")
    dfs = app.semnet.find_path(SG.C_Investigator, SG.C_ModelVersion, "dfs")
    assert bfs.found and dfs.found
    assert bfs.path[0] == "Исследователь"
    # поиск в ширину даёт кратчайший путь, порядок обхода у методов разный
    assert len(bfs.path) <= len(dfs.path)
    assert bfs.visited != dfs.visited


def test_query_templates_return_rows(app):
    with_rows = 0
    for template in app.semnet.query_templates():
        rows = app.store.select(template["sparql"])
        assert isinstance(rows, list)
        if rows:
            with_rows += 1
    assert with_rows >= 4, "пять видов запросов должны возвращать подстановки"


def test_relations_are_checked_against_vocabulary(app):
    # связь «выполняет» из роли в роль запрещена словарём
    problems = app.check_relation(SG.C_Investigator, SG.performs, SG.C_Supervisor)
    assert problems
    # а роль → процесс разрешена
    assert not app.check_relation(SG.C_Investigator, SG.performs, SG.C_PrepareStage)


def test_add_vertex_and_relation_are_persisted(app):
    concept = app.add_concept(
        "Оператор роботизированной стойки",
        "role",
        "Специалист, который управляет роботизированной камерой.",
        SG.C_ClinicalParticipant,
    )
    ok, problems = app.add_relation(concept, SG.performs, SG.C_TrainStage)
    assert ok, problems
    # после перезагрузки из файлов вершина и связь на месте
    app.reload()
    stored = app.semnet.concept(concept)
    assert stored.label == "Оператор роботизированной стойки"
    assert (concept, SG.performs, SG.C_TrainStage) in app.store.semantic


def test_delete_vertex_removes_links_and_prototype(app):
    concept, frame_cls = app.add_concept_with_frame(
        "Оператор роботизированной стойки", "role", "", SG.C_ClinicalParticipant
    )
    ok, problems = app.add_relation(concept, SG.performs, SG.C_TrainStage)
    assert ok, problems
    report = app.delete_concept(concept)
    assert report["frame"] == frame_cls
    assert report["incoming"], "ссылка на фрейм-прототип должна попасть в отчёт"
    # после перезагрузки из файлов ни вершины, ни прототипа, ни ссылок нет
    app.reload()
    assert (concept, None, None) not in app.store.semantic
    assert (None, None, concept) not in app.store.semantic
    assert (frame_cls, None, None) not in app.store.frames
    assert (None, None, frame_cls) not in app.store.frames


def test_validation_catches_broken_network(app):
    # изолированная вершина без связей
    iris = app.add_concept("Одинокое понятие", "role", "Ни с чем не связано.")
    issues = app.semnet.validate()
    assert any(issue.code == "isolated" for issue in issues)
    # цикл «является»
    app.store.semantic.add((iris, SG.isA, iris))
    app.store.save("semantic")
    issues = app.semnet.validate()
    assert any(issue.code == "is_a_cycle" for issue in issues)


def test_group_filter_keeps_only_requested_relations(app):
    data = app.semnet.graph_data(
        groups=["process"], relation_keys=["precedes"]
    )
    assert data["nodes"], "в группе процессов должны быть понятия"
    assert all(node["group"] == "process" for node in data["nodes"])
    assert all(edge["predicate"] == "precedes" for edge in data["edges"])
