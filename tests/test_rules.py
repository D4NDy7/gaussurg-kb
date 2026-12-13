"""Продукции: объём, цепочки, конфликты, объяснение, обратный вывод."""
from __future__ import annotations

from rdflib import Literal, URIRef

from gaussurg.config import SG
from gaussurg.rules import InferenceError


def test_rule_base_volume_and_shape(app):
    rules = app.engine.rules()
    assert len(rules) >= 20
    for rule in rules:
        assert rule.head, f"{rule.rule_id}: нет заключения"
        assert rule.body, f"{rule.rule_id}: нет условия"
        assert rule.source is not None, f"{rule.rule_id}: нет источника"
        assert rule.rule_text and rule.precondition and rule.post_action
    conflict_groups = {rule.conflict_group for rule in rules if rule.conflict_group}
    assert conflict_groups, "должна быть объявлена пара конфликтующих правил"


def test_forward_chaining_builds_long_chain(app):
    app.reset_derived()
    result = app.engine.run_forward(trace_name="pytest_forward")
    fired = list(dict.fromkeys(result.fired))
    for expected in ["R01", "R03", "R06", "R07", "R09", "R11", "R12"]:
        assert expected in fired, f"в цепочке нет {expected}: {fired}"
    assert len(result.cycles) >= 8
    # глубина цепочки: заключение одного правила служит условием другого
    assert len(fired) >= 8


def test_conflict_is_resolved_by_priority(app):
    app.reset_derived()
    result = app.engine.run_forward(trace_name="pytest_conflict")
    conflicts = [c for cycle in result.cycles for c in cycle.conflicts]
    assert conflicts, "при равенстве метрик R14 и R15 должны конфликтовать"
    conflict = conflicts[0]
    assert set(conflict["rules"]) == {"R14", "R15"}
    assert conflict["policy"] == "priority"
    decisions = {str(value) for value in app.store.frames.objects(SG["MODEL-v3"], SG.promotionDecision)}
    assert decisions == {str(SG.DecisionKeep)}, decisions


def test_explanation_returns_rule_chain(app):
    app.reset_derived()
    app.engine.run_forward(trace_name="pytest_explain")
    chain = app.engine.explain_triple(
        (SG["MODEL-v3"], SG.promotionDecision, SG.DecisionKeep)
    )
    rules = [item["rule"] for item in chain if item["rule"]]
    assert "R15" in rules
    assert any(item["rule"] is None for item in chain), "в цепочке должны быть исходные факты"


def test_backward_chaining_proves_hypothesis(app):
    app.reset_derived()
    app.engine.run_forward(trace_name="pytest_bw")
    # убираем готовый факт, чтобы гипотезу пришлось выводить правилом
    app.store.frames.remove((SG["MODEL-v3"], SG.reportStatus, None))
    app.store.save("frames")
    result = app.engine.run_backward(
        (SG["MODEL-v3"], SG.reportStatus, SG.ReportPending), ask=None
    )
    assert result.proven
    assert result.tree["children"], "должно быть дерево разбора цели"
    assert result.tree["children"][0]["rule"] == "R18"


def test_backward_chaining_asks_for_missing_value(app):
    app.reset_derived()
    app.engine.run_forward(trace_name="pytest_bw2")
    app.store.frames.remove((SG["MODEL-v3"], SG.reportStatus, None))
    app.store.frames.remove((SG["MODEL-v3"], SG.supervisorApproved, None))
    app.store.save("frames")
    result = app.engine.run_backward(
        (SG["MODEL-v3"], SG.reportStatus, SG.ReportPending), ask=None
    )
    assert not result.proven
    assert any(item.get("answer") is None for item in result.asked), (
        "механизм должен запросить значение отсутствующего слота"
    )


def test_new_rule_is_validated_and_added(app):
    bad_core = "PREFIX sg: <http://example.org/gaussurg#> INSERT { ?x sg:foo 1 } WHERE { ?x a sg:Stage . }"
    with_exception = None
    try:
        app.add_rule(
            rule_id="R99",
            scope=SG["SCN-6"],
            precondition="тест",
            core=bad_core,
            rule_text="тест",
            post_action="log_event",
            priority=1,
            specificity=1,
            source=SG.C_RegManifest,
        )
    except InferenceError as exc:
        with_exception = str(exc)
    assert with_exception, "правило со ссылкой на необъявленное свойство должно быть отклонено"

    good_core = (
        "PREFIX sg: <http://example.org/gaussurg#>\n"
        "INSERT { ?m sg:reportStatus sg:ReportPending }\n"
        "WHERE { ?m a sg:ModelVersion ; sg:modelPsnr ?p . FILTER (?p < 18) }"
    )
    ok, message = app.engine.validate_core(good_core)
    assert ok, message
    rule = app.add_rule(
        rule_id="R25",
        scope=SG["SCN-6"],
        precondition="низкий PSNR",
        core=good_core,
        rule_text="ЕСЛИ PSNR ниже 18 ТО отчёт ждёт утверждения",
        post_action="log_event",
        priority=4,
        specificity=1,
        source=SG.C_RegPhotometric,
    )
    assert rule.rule_id == "R25"
    assert app.engine.rule_by_id("R25") is not None
    conflicts = app.engine.conflicts_with_existing(good_core, exclude=rule.iri)
    assert conflicts, "новое правило пишет тот же слот, что R17 и R18"


def test_recommendations_are_produced_with_basis(app):
    app.reset_derived()
    result = app.engine.run_forward(trace_name="pytest_rec")
    assert result.recommendations, "правила должны выдавать рекомендации"
    rules = {item["rule"] for item in result.recommendations}
    assert "R15" in rules or "R14" in rules
    for item in result.recommendations:
        assert item["text"], "у рекомендации должен быть текст"
        assert item["addressee"], "у рекомендации должен быть адресат"
        assert item["rule_text"], "нужно основание — словесная форма правила"
    trace = result.trace_path.read_text(encoding="utf-8")
    assert "РЕКОМЕНДАЦИИ ПО ИТОГАМ ВЫВОДА" in trace


def test_trace_file_is_written(app):
    app.reset_derived()
    result = app.engine.run_forward(trace_name="pytest_trace")
    assert result.trace_path is not None
    text = result.trace_path.read_text(encoding="utf-8")
    assert "ТРАССА ПРЯМОГО ВЫВОДА" in text
    assert "R01" in text
