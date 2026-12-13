"""Экран «Сценарии»: схема фрейм-сценария, пошаговое исполнение,
журнал шагов и слоты фрейма-экземпляра сценария."""
from __future__ import annotations

from rdflib import URIRef

import streamlit as st

from ..config import SG
from .common import get_app, render_graph, show_table, store


def _scene_graph(app, scenario: URIRef, info: dict, fired: list[str]) -> dict:
    runner = app.scenario
    scenes = runner.scenes(scenario)
    current = info.get("current")
    visited = set(
        str(scene) for scene in store().frames.objects(info.get("run"), SG.visitedScene)
    ) if info.get("run") else set()
    nodes = []
    for scene in scenes:
        atypical = store().one(scene, SG.atypicalScene)
        if scene == current:
            color = "#4C78E8"
        elif atypical is not None and str(atypical).lower() == "true":
            color = "#E8A33D"
        elif str(scene) in visited:
            color = "#3FA66A"
        else:
            color = "#C9D1D9"
        nodes.append(
            {
                "id": str(scene).rsplit("#", 1)[-1],
                "label": f"{store().one(scene, SG.sceneNumber, '?')}. {store().label(scene)}",
                "color": color,
                "title": str(store().one(scene, SG.actionText, "")),
                "shape": "box" if atypical is None else "ellipse",
            }
        )
    edges = []
    for scene in scenes:
        plain = store().one(scene, SG.nextScene)
        if plain is not None:
            edges.append(
                {
                    "source": str(scene).rsplit("#", 1)[-1],
                    "target": str(plain).rsplit("#", 1)[-1],
                    "label": "далее",
                    "arrows": "to",
                }
            )
        for transition in runner.transitions(scene):
            rule_id = transition["rule_id"]
            edges.append(
                {
                    "source": str(scene).rsplit("#", 1)[-1],
                    "target": str(transition["target"]).rsplit("#", 1)[-1],
                    "label": f"по {rule_id}" if rule_id else "переход",
                    "dashes": rule_id not in fired,
                    "arrows": "to",
                    "color": "#D95C5C" if rule_id in fired else "#9AA4AF",
                }
            )
    return {"nodes": nodes, "edges": edges}


def render() -> None:
    app = get_app()
    runner = app.scenario
    scenarios = runner.scenarios()
    st.subheader("Сценарии — процедура контура по шагам")
    st.caption(
        "Сценарий, его сцены и переходы лежат в графе знаний. На каждом шаге "
        "пересчитываются правила сферы применения сцены, и переход выбирает "
        "сработавшее правило."
    )
    if not scenarios:
        st.warning("В базе знаний нет сценариев.")
        return

    scenario = st.selectbox(
        "Сценарий", scenarios, format_func=store().label, key="scenario_choice"
    )
    run_key = "run_iri"
    run = st.session_state.get(run_key)
    if run is not None and str(store().one(run, SG.runScenario)) != str(scenario):
        run = None

    col1, col2, col3, col4 = st.columns(4)
    fresh = st.checkbox(
        "Пересчитать выводы перед запуском (правила сработают в сценах)",
        value=True,
        key="scenario_reset",
    )
    if col1.button("Запустить сценарий", type="primary", width="stretch"):
        if fresh:
            app.reset_derived()
        run = runner.start(scenario, app.author)
        st.session_state[run_key] = run
        st.session_state["scenario_log"] = []
        st.rerun()
    if col2.button("Один шаг", disabled=run is None, width="stretch"):
        if run is not None:
            result = runner.step(run)
            st.session_state.setdefault("scenario_log", []).append(result)
            st.rerun()
    if col3.button("До конца", disabled=run is None, width="stretch"):
        if run is not None:
            results = runner.run_to_end(run)
            st.session_state.setdefault("scenario_log", []).extend(results)
            st.rerun()
    if col4.button("Сбросить", disabled=run is None, width="stretch"):
        if run is not None:
            runner.reset(run)
        st.session_state[run_key] = None
        st.session_state["scenario_log"] = []
        st.rerun()

    if run is None:
        st.info("Нажмите «Запустить сценарий»: создастся фрейм-экземпляр сценария.")
    info = runner.run_info(run) if run is not None else {}
    info["run"] = run
    fired = [str(store().one(run, SG.lastRule))] if run is not None else []
    fired_ids = [store().label(rule) for rule in store().frames.objects(run, SG.lastRule)] if run is not None else []

    # ---------------- схема сценария ----------------
    data = _scene_graph(app, scenario, info, fired_ids)
    render_graph(
        data["nodes"],
        data["edges"],
        height=500,
        physics=False,
        hierarchical=True,
        show_edge_labels=True,
        font_size=15,
        level_separation=100,
        node_spacing=240,
        key="scene_graph",
    )
    st.caption(
        "Синяя сцена — текущая, зелёные — пройденные, оранжевые — нетипичные, "
        "пунктирные переходы ещё не выбирались правилами."
    )

    left, right = st.columns([3, 2])
    with left:
        if run is not None:
            current = info["current"]
            st.markdown(f"#### Текущая сцена: {info['current_label']}")
            number = store().one(current, SG.sceneNumber, "—")
            action = store().one(current, SG.actionText, "—")
            query = store().one(current, SG.preconditionQuery, "")
            st.markdown(f"**Сцена {number}.** {action}")
            if query:
                ok = runner.precondition(current)
                st.code(str(query), language="sparql")
                if ok:
                    st.success("Предусловие выполнено")
                else:
                    st.warning("Предусловие не выполнено")
            transitions = runner.transitions(current)
            if transitions:
                show_table(
                    [
                        {
                            "Правило": t["rule_id"],
                            "Приоритет": t["priority"],
                            "В сцену": store().label(t["target"]),
                        }
                        for t in transitions
                    ]
                )
            steps = st.session_state.get("scenario_log", [])
            if steps and steps[-1].question:
                question = steps[-1].question
                st.markdown(f"**Вопрос пользователю:** {question['question']}")
                answer = st.text_input(
                    f"Значение слота «{question['slot_label']}»",
                    key="scenario_answer",
                )
                if st.button("Ответить и продолжить", type="primary"):
                    result = runner.answer(run, answer, app.author)
                    st.session_state.setdefault("scenario_log", []).append(result)
                    st.rerun()

        st.markdown("**Журнал шагов**")
        entries = info.get("log", [])
        if entries:
            for entry in entries:
                st.code(entry, language="text")
        else:
            st.info("Шагов пока нет.")

    with right:
        if run is not None:
            st.markdown("**Фрейм-экземпляр сценария**")
            show_table(
                [
                    {"Слот": "Сценарий", "Значение": store().label(store().one(run, SG.runScenario, "—"))},
                    {"Слот": "Текущая сцена", "Значение": info["current_label"]},
                    {"Слот": "Состояние", "Значение": info["state"]},
                    {"Слот": "Шагов", "Значение": info["steps"]},
                    {
                        "Слот": "Правило последнего перехода",
                        "Значение": store().label(info["last_rule"]) if info["last_rule"] else "—",
                    },
                    {"Слот": "Начат", "Значение": store().one(run, SG.runStartedAt, "—")},
                ]
            )
            st.caption(
                "Экземпляр заполняется по ходу исполнения: сцены, состояние, "
                "правило перехода и журнал шагов записываются в граф."
            )
            st.markdown("**Что изменилось после шага**")
            steps = st.session_state.get("scenario_log", [])
            if steps:
                last = steps[-1]
                st.write(
                    f"Сцена «{last.scene_label}»: правил сработало {len(last.fired)}, "
                    f"новых триплетов {len(last.added)}, статус {last.status}"
                )
                for triple in last.added[:8]:
                    st.code(" — ".join(triple), language="text")
            run_recommendations = runner.recommendations.get(run) or []
            if run_recommendations:
                st.markdown("**Рекомендация по итогам прогона**")
                last_recommendation = run_recommendations[-1]
                st.success(last_recommendation["text"])
                st.caption(
                    f"Кому: {last_recommendation['addressee'] or 'пользователю'} · "
                    f"правило {last_recommendation['rule']} · "
                    f"основание: {last_recommendation['basis'] or last_recommendation['rule_text']}"
                )

    st.divider()
    if app.last_rebuild:
        st.markdown("**Порядок перестроения после последнего изменения**")
        show_table([step.as_row() for step in app.last_rebuild])
