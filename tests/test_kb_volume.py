"""Проверка объёма и связности базы знаний (минимум допуска к защите)."""
from __future__ import annotations

from gaussurg.config import SG


def test_semantic_network_volume(app):
    concepts = app.semnet.concepts()
    links = app.semnet.links()
    relations = app.semnet.relations()
    assert len(concepts) >= 40, "нужно не менее 40 понятий"
    assert len(links) >= 60, "нужно не менее 60 связей"
    concept_families = {spec.family_label for spec in relations}
    assert len(concept_families) >= 8, "нужно не менее 8 типов отношений"
    kinds = {concept.group for concept in concepts}
    assert kinds == {
        "role",
        "goal",
        "process",
        "information",
        "physical",
        "rule",
        "system",
    }, "должны быть представлены все группы понятий из задания"


def test_semantic_network_is_valid(app):
    issues = app.semnet.validate()
    errors = [issue for issue in issues if issue.severity == "error"]
    assert not errors, [issue.message for issue in errors]


def test_ako_hierarchy_is_deep_enough(app):
    # Stage -> DataStage -> PrepareStage: три уровня
    chain = app.frames.ancestors(SG.PrepareStage)
    assert len(chain) >= 2
    # и в семантической сети цепочка «является» тоже не короче трёх уровней
    chain = app.semnet.is_a_chain(SG.C_PrepareStage)
    assert len(chain) >= 2
    transitive = [spec for spec in app.semnet.relations() if spec.transitive]
    assert transitive, "должны быть транзитивные отношения"


def test_nary_relation_through_event(app):
    rows = app.store.select(
        """SELECT ?session ?role ?asset WHERE {
             ?session sg:isA* sg:C_RunEvent ;
                      sg:performedBy ?role ;
                      sg:uses ?asset .
           }"""
    )
    assert rows, "N-арное отношение через вершину-событие не найдено"


def test_glossary_terms_have_definitions(app):
    concepts = app.semnet.concepts()
    with_definition = [c for c in concepts if c.definition.strip()]
    assert len(with_definition) >= 30, "глоссарий должен содержать 30+ терминов"
    assert len(with_definition) / len(concepts) > 0.9
