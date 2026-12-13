"""Экран «Правила и вывод»: база продукций, прямой и обратный вывод,
объяснение «как получено», разрешение конфликтов, добавление правила."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from rdflib import Literal, URIRef

from ..config import SG
from ..rules import BackwardResult, InferenceError
from .common import get_app, show_table, store


def _render_tree(node: dict, depth: int = 0) -> None:
    st.markdown("&nbsp;" * (4 * depth) + f"- **{node.get('goal')}** — {node.get('result', '')}")
    if node.get("rule"):
        st.markdown(
            "&nbsp;" * (4 * depth + 4)
            + f"*правило {node['rule']}: {node.get('rule_text', '')}*"
        )
    for child in node.get("children", []):
        _render_tree(child, depth + 1)
    for subgoal in node.get("subgoals", []):
        st.markdown(
            "&nbsp;" * (4 * depth + 4)
            + f"· {subgoal['goal']} — {subgoal['result']}"
        )


def render() -> None:
    app = get_app()
    engine = app.engine

    st.subheader("Правила и вывод")
    st.caption(
        "Продукции в форме <i, Q, P, A → B, N>. Ядро правила — запрос SPARQL Update: "
        "WHERE задаёт условие A, INSERT задаёт заключение B."
    )

    rules = engine.rules(only_active=False)
    show_table(
        [
            {
                "Правило": rule.rule_id,
                "Сфера применения Q": store().label(rule.scope) if rule.scope else "—",
                "Условие P": rule.precondition,
                "Приоритет": rule.priority,
                "Специфичность": rule.specificity,
                "Источник": store().label(rule.source) if rule.source else "—",
                "Постусловие N": rule.post_action,
            }
            for rule in rules
        ]
    )

    tabs = st.tabs(["Карточка правила", "Прямой вывод", "Обратный вывод", "Добавить правило"])

    # ==================================================================
    with tabs[0]:
        rule_ids = {rule.rule_id: rule for rule in rules}
        chosen = st.selectbox("Правило", list(rule_ids), key="rule_choice")
        rule = rule_ids[chosen]
        col1, col2 = st.columns([2, 1])
        with col1:
            st.markdown(f"**{rule.rule_id}** — {rule.rule_text}")
            st.markdown(
                f"**Q (сфера):** {store().label(rule.scope) if rule.scope else '—'}  \n"
                f"**P (условие применимости):** {rule.precondition}  \n"
                f"**N (постусловие):** {rule.post_action}"
            )
            st.markdown("**Ядро A → B (SPARQL Update)**")
            st.code(rule.core, language="sparql")
        with col2:
            st.metric("Приоритет", rule.priority)
            st.metric("Специфичность", rule.specificity)
            source = rule.source
            if source is not None:
                st.caption(
                    f"Источник: «{store().label(source)}». "
                    "Вершина группы «бизнес-правила и ограничения»."
                )
            if rule.conflict_group:
                st.caption(f"Группа конфликта: {store().label(rule.conflict_group)}")

    # ==================================================================
    with tabs[1]:
        col1, col2, col3 = st.columns([2, 2, 1])
        if col1.button("Запустить прямой вывод", type="primary", width="stretch"):
            result = app.run_forward(trace_name="ui_forward")
            st.session_state["forward_result"] = result
            st.rerun()
        if col2.button("Сбросить выводы и пересчитать", width="stretch"):
            removed = app.reset_derived()
            result = app.run_forward(trace_name="ui_forward")
            st.session_state["forward_result"] = result
            st.info(f"Удалено выведенных триплетов: {removed}")
            st.rerun()
        if col3.button("Перестроить всё", width="stretch"):
            app.rebuild("ручной пересчёт из экрана правил")
            st.rerun()

        result = st.session_state.get("forward_result")
        if result is None:
            st.info("Нажмите «Запустить прямой вывод».")
        else:
            st.markdown(
                f"**Сработало правил:** {len(result.fired)} ({', '.join(dict.fromkeys(result.fired)) or '—'}) · "
                f"циклов: {len(result.cycles)} · время: {result.seconds:.2f} с"
            )
            show_table(
                [
                    {
                        "Цикл": cycle.number,
                        "Правило": cycle.rule,
                        "Подстановок": cycle.matches,
                        "Добавлено": "; ".join(
                            " — ".join(triple) for triple in cycle.added[:3]
                        ),
                        "Конфликты": "; ".join(
                            f"{c['subject']}.{c['predicate']}: "
                            f"{', '.join(c['rules'])} → {c.get('policy', 'priority')}"
                            for c in cycle.conflicts
                        )
                        or "—",
                    }
                    for cycle in result.cycles
                ]
            )
            if result.trace_path:
                st.caption(f"Трасса сохранена: {result.trace_path}")

            conclusions = result.conclusions
            recommendations = getattr(result, "recommendations", [])
            if recommendations:
                last = recommendations[-1]
                st.markdown("### Рекомендация")
                st.success(last["text"])
                st.caption(
                    f"**Кому:** {last['addressee'] or 'пользователю'} · "
                    f"**Правило:** {last['rule']} — {last['rule_text']} · "
                    f"**Факты:** {last['basis'] or '—'}"
                )
                if len(recommendations) > 1:
                    with st.expander("Все рекомендации прогона", expanded=False):
                        show_table(
                            [
                                {
                                    "Правило": item["rule"],
                                    "Рекомендация": item["text"],
                                    "Кому": item["addressee"],
                                    "Основание": item["rule_text"],
                                }
                                for item in recommendations
                            ]
                        )
            if conclusions:
                st.markdown("**Заключения последнего вывода**")
                options = [" — ".join(triple) for triple in conclusions]
                chosen = st.selectbox("Как получено?", options, key="explain_choice")
                if st.button("Объяснить вывод"):
                    triple = conclusions[options.index(chosen)]
                    st.session_state["explain_triple"] = triple
                triple = st.session_state.get("explain_triple")
                if triple:
                    iri = (URIRef(triple[0]), URIRef(triple[1]), URIRef(triple[2]))
                    chain = engine.explain_triple(iri)
                    show_table(
                        [
                            {
                                "Факт / заключение": " — ".join(item["triple"]),
                                "Правило": item["rule"] or "факт базы",
                                "Цикл": item.get("cycle", "—"),
                                "Сфера": item.get("scope", ""),
                                "Словесная форма": item.get("rule_text", ""),
                                "Источник": item.get("source", ""),
                            }
                            for item in chain
                        ]
                    )

    # ==================================================================
    with tabs[2]:
        st.caption(
            "Гипотеза проверяется от заключения к условиям: механизм ищет правила, "
            "которые пишут нужный слот, и спрашивает значения, которых нет в базе."
        )
        instances = {store().label(i): i for i in app.frames.all_instances()}
        predicates: dict[str, URIRef] = {}
        for cls in app.frames.frame_classes():
            for slot in app.frames.slots_of(cls.iri):
                if slot.kind == "object":
                    predicates[slot.label] = slot.iri
        predicates.update(
            {
                "Статус стадии": SG.stageStatus,
                "Решение о продвижении": SG.promotionDecision,
                "Статус отчёта": SG.reportStatus,
                "Статус прогона": SG.runStatus,
            }
        )
        col1, col2, col3 = st.columns(3)
        subject_label = col1.selectbox("Фрейм", list(instances), key="bw_subject")
        predicate_label = col2.selectbox("Слот", list(predicates), key="bw_predicate")
        object_label = col3.selectbox(
            "Значение",
            [
                app.store.label(value)
                for value in app.store.frames.objects(
                    instances[subject_label], predicates[predicate_label]
                )
            ]
            or ["—"],
            key="bw_object",
        )

        if st.button("Проверить гипотезу", type="primary"):
            subject = instances[subject_label]
            predicate = predicates[predicate_label]
            object_term = (
                next(
                    (
                        value
                        for value in app.store.frames.objects(subject, predicate)
                        if app.store.label(value) == object_label
                    ),
                    None,
                )
                if object_label != "—"
                else None
            )
            if object_term is None:
                st.warning("Сначала выберите значение гипотезы из существующих.")
            else:
                result = engine.run_backward(
                    (subject, predicate, object_term), ask=None, trace_name="ui_backward"
                )
                st.session_state["backward_result"] = result

        result: BackwardResult | None = st.session_state.get("backward_result")
        if result is not None:
            if result.proven:
                st.success(f"Гипотеза «{result.hypothesis}» доказана")
            else:
                st.warning(f"Гипотеза «{result.hypothesis}» не доказана")
            st.markdown("**Дерево разбора цели**")
            _render_tree(result.tree)
            unanswered = [item for item in result.asked if item.get("answer") is None]
            if unanswered:
                st.markdown("**Требуются значения слотов**")
                st.caption(
                    "Механизм спрашивает значение, потому что без него не выполнится "
                    "условие целевого правила. Вопрос показан вместе с целью."
                )
                values: dict[str, str] = {}
                for item in unanswered:
                    st.caption(f"Цель: {item['goal']} · правило {item['rule']}")
                    values[item["subject"] + "|" + item["predicate"]] = st.text_input(
                        item["question"], key="bw_" + item["predicate"][-12:]
                    )
                if st.button("Записать значения и проверить снова"):
                    for key, raw in values.items():
                        subject_iri, predicate_iri = key.split("|", 1)
                        if raw.strip():
                            app.frames.set_slot(
                                URIRef(subject_iri), URIRef(predicate_iri), raw, app.author
                            )
                    st.rerun()
            if result.trace_path:
                st.caption(f"Трасса сохранена: {result.trace_path}")

    # ==================================================================
    with tabs[3]:
        st.caption(
            "Новое правило проверяется на синтаксис SPARQL, ссылки на объявленные "
            "свойства и конфликты с существующими правилами."
        )
        scenes = app.scenario.scenes(app.scenario.scenarios()[0]) if app.scenario.scenarios() else []
        scope_options = {"— сценарий целиком —": None}
        scope_options.update({store().label(scene): scene for scene in scenes})
        sources = {
            concept.label: concept.iri
            for concept in app.semnet.concepts(group="rule")
        }
        with st.form("add_rule"):
            col1, col2 = st.columns(2)
            rule_id = col1.text_input("Имя правила i", placeholder="R25")
            scope_label = col2.selectbox("Сфера применения Q", list(scope_options))
            precondition = st.text_input("Условие применимости P", placeholder="метрики получены")
            rule_text = st.text_input(
                "Словесная форма A → B",
                placeholder="ЕСЛИ PSNR ниже 18 ТО версия отклонена",
            )
            recommendation = st.text_input(
                "Рекомендация пользователю",
                placeholder="Не публиковать кейс и переобучить модель",
            )
            addressee_options = {
                concept.label: concept.iri
                for concept in app.semnet.concepts(group="role")
            }
            addressee_label = st.selectbox(
                "Кому адресована рекомендация", list(addressee_options)
            )
            core = st.text_area(
                "Ядро A → B (SPARQL Update)",
                height=180,
                placeholder=(
                    "PREFIX sg: <http://example.org/gaussurg#>\n"
                    "INSERT { ?m sg:reportStatus sg:ReportPending }\n"
                    "WHERE { ?m a sg:ModelVersion ; sg:modelPsnr ?p . FILTER (?p < 18) }"
                ),
            )
            col3, col4, col5 = st.columns(3)
            priority = col3.number_input("Приоритет", 1, 10, 2)
            specificity = col4.number_input("Специфичность", 1, 10, 1)
            post_action = col5.selectbox(
                "Постусловие N",
                [
                    "log_event",
                    "log_promotion_decision",
                    "notify_supervisor",
                    "publish_report",
                ],
            )
            source_label = st.selectbox("Источник (вершина сети)", list(sources))
            submitted = st.form_submit_button("Проверить и добавить правило", type="primary")

        if submitted:
            ok, message = engine.validate_core(core)
            if not ok:
                st.error(f"Ядро отклонено: {message}")
            else:
                st.success(f"Синтаксис корректен: {message}")
                conflicts = engine.conflicts_with_existing(core)
                if conflicts:
                    st.warning(
                        "Правило пишет тот же слот, что: "
                        + "; ".join(
                            f"{c['rule']} (приоритет {c['priority']}, "
                            f"слоты {', '.join(c['predicates'])})"
                            for c in conflicts
                        )
                        + ". Задайте приоритет, чтобы конфликт разрешался объявленной стратегией."
                    )
                try:
                    rule = app.add_rule(
                        rule_id=rule_id,
                        scope=scope_options[scope_label],
                        precondition=precondition,
                        core=core,
                        rule_text=rule_text,
                        post_action=post_action,
                        priority=int(priority),
                        specificity=int(specificity),
                        source=sources[source_label],
                        recommendation=recommendation,
                        addressee=addressee_options[addressee_label],
                    )
                    app.rebuild(f"добавлено правило {rule.rule_id}")
                    st.success(f"Правило {rule.rule_id} добавлено, вывод перезапущен")
                    st.rerun()
                except (InferenceError, ValueError) as exc:
                    st.error(str(exc))

    st.divider()
    if app.last_rebuild:
        st.markdown("**Порядок перестроения после последнего изменения**")
        show_table([step.as_row() for step in app.last_rebuild])
    st.caption(
        "Стратегии разрешения конфликтов объявлены в графе правил: "
        "для решения о продвижении — приоритет, для флагов качества — специфичность."
    )
