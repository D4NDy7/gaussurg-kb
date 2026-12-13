"""Общие элементы интерфейса: доступ к приложению, панель изменений, граф."""
from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from ..app import KnowledgeApp
from ..config import GROUP_COLORS, GROUPS, LOG_DIR
from ..store import KnowledgeStore


def get_app() -> KnowledgeApp:
    if "app" not in st.session_state:
        st.session_state.app = KnowledgeApp()
        st.session_state.nav = "Семантическая сеть"
    return st.session_state.app


def reset_app(reload: bool = True) -> None:
    app = st.session_state.get("app")
    if app is not None and reload:
        app.reload()
    else:
        st.session_state.pop("app", None)


def store() -> KnowledgeStore:
    return get_app().store


# ======================================================================
# Графы
# ======================================================================
def render_graph(
    nodes: list[dict],
    edges: list[dict],
    *,
    height: int = 620,
    physics: bool = True,
    hierarchical: bool = False,
    directed: bool = True,
    key: str = "graph",
    spring_length: int = 420,
    show_edge_labels: bool = False,
    width: int = 1150,
    level_separation: int = 220,
    node_spacing: int = 260,
) -> Any:
    """Нарисовать граф и вернуть идентификатор выбранной вершины.

    spring_length задаёт расстояние между вершинами (в пикселях): для больших
    сетей его увеличивают, иначе подписи перекрываются и граф не читается.
    """
    from streamlit_agraph import Config, Edge, Node, agraph

    if not nodes:
        st.info("Нет вершин для отображения: измените фильтры.")
        return None

    ag_nodes = [
        Node(
            id=node["id"],
            label=node.get("label", node["id"]),
            title=node.get("title", ""),
            color=node.get("color") or "#97C2FC",
            shape=node.get("shape", "dot"),
            size=node.get("size", 14),
        )
        for node in nodes
    ]
    ag_edges = []
    for edge in edges:
        options: dict[str, Any] = {}
        if edge.get("label"):
            options["label"] = edge["label"]
        if edge.get("color"):
            options["color"] = edge["color"]
        if edge.get("dashes"):
            options["dashes"] = True
        if edge.get("arrows"):
            options["arrows"] = edge["arrows"]
        ag_edges.append(Edge(source=edge["source"], target=edge["target"], **options))

    # отталкивание и длина пружины: главные настройки читаемости vis-network
    physics_options = {
        "enabled": physics,
        "solver": "barnesHut",
        "barnesHut": {
            "gravitationalConstant": -22000,
            "centralGravity": 0.06,
            "springLength": spring_length,
            "springConstant": 0.012,
            "damping": 0.15,
            "avoidOverlap": 1.0,
        },
        "stabilization": {"enabled": True, "iterations": 900, "updateInterval": 25},
        "minVelocity": 0.4,
    }
    config = Config(
        height=height,
        width=width,
        directed=directed,
        physics=physics_options,
        hierarchical=hierarchical,
        nodeHighlightBehavior=True,
        highlightColor="#F7A7A6",
        collapsible=False,
        backgroundColor="#FFFFFF",
        node={"labelProperty": "label"},
        nodes={
            "font": {
                "size": 15,
                "face": "DejaVu Sans",
                "strokeWidth": 4,
                "strokeColor": "#FFFFFF",
            },
            "borderWidth": 1,
        },
        edges={
            "smooth": {"enabled": False},
            "color": {"opacity": 0.5, "highlight": "#2F5FD0"},
            "width": 1,
        },
        interaction={
            "hover": True,
            "hoverConnectedEdges": True,
            "navigationButtons": True,
            "tooltipDelay": 120,
            "zoomView": True,
        },
        link={"labelProperty": "label", "renderLabel": show_edge_labels},
        levelSeparation=level_separation,
        nodeSpacing=node_spacing,
        treeSpacing=max(node_spacing, 300),
        direction="UD",
    )
    return agraph(ag_nodes, ag_edges, config)


def concept_graph_data(
    app: KnowledgeApp,
    groups: list[str],
    relations: list[str],
    visited: list[str] | None = None,
) -> dict:
    return app.semnet.graph_data(groups=groups, relation_keys=relations, visited=visited)


# ======================================================================
# Панель «Что изменилось»
# ======================================================================
STATUS_ICON = {"ok": "✅", "warn": "⚠️", "error": "⛔"}


def change_panel(app: KnowledgeApp, limit: int = 12) -> None:
    st.markdown("### Что изменилось")
    st.caption(
        "Каждое действие пишется в журнал: проверка, перестроение сети и фреймов, "
        "сработавшие демоны, вывод и переходы сценария."
    )
    entries = app.journal.last(limit)
    if not entries:
        st.info("Пока изменений нет. Добавьте вершину, фрейм, правило или запустите вывод.")
        return
    for entry in entries:
        icon = STATUS_ICON.get(entry.status, "•")
        with st.expander(f"{icon} {entry.category}: {entry.title}", expanded=False):
            st.caption(f"{entry.at} · {entry.source or 'интерфейс'}")
            if entry.detail:
                st.write(entry.detail)
            for line in entry.triple_lines():
                st.code(line, language="text")

    if st.button("Выгрузить журнал в файл", width="stretch", key="export_journal"):
        path = app.export_journal()
        st.success(f"Журнал сохранён: {path}")
    with st.expander("Файлы журналов", expanded=False):
        for name in ("changes.log", "journal.txt", "trace_forward.txt"):
            path = LOG_DIR / name
            if path.exists():
                st.caption(f"{name}: {path}")


# ======================================================================
# Таблицы
# ======================================================================
def show_table(rows: list[dict], columns: list[str] | None = None) -> None:
    if not rows:
        st.info("Нет данных.")
        return
    frame = pd.DataFrame(rows)
    if columns:
        present = [c for c in columns if c in frame.columns]
        frame = frame[present]
    st.dataframe(frame, width="stretch", hide_index=True)


def show_issues(issues: list, key_prefix: str = "issues") -> None:
    if not issues:
        st.success("Проверка пройдена, замечаний нет.")
        return
    rows = [
        {
            "Уровень": "ошибка" if issue.severity == "error" else "предупреждение",
            "Код": issue.code,
            "Сообщение": issue.message,
            "Вершины": ", ".join(issue.nodes),
        }
        for issue in issues
    ]
    frame = pd.DataFrame(rows)
    errors = int((frame["Уровень"] == "ошибка").sum())
    st.dataframe(frame, width="stretch", hide_index=True)
    if errors:
        st.error(f"Найдено ошибок: {errors}")
    else:
        st.warning(f"Найдено предупреждений: {len(frame)}")


def group_badge(group: str) -> str:
    color = GROUP_COLORS.get(group, "#888888")
    return f":color[{GROUPS.get(group, group)}]{{style='color:{color}'}}"


def set_nav(target: str) -> None:
    st.session_state.nav = target


def concept_options(app: KnowledgeApp) -> dict[str, str]:
    """Подписи понятий → IRI для селектов."""
    options: dict[str, str] = {}
    for concept in app.semnet.concepts():
        label = f"{concept.label} ({GROUPS.get(concept.group, concept.group)})"
        options[label] = str(concept.iri)
    return options


def frame_options(app: KnowledgeApp) -> dict[str, str]:
    options: dict[str, str] = {}
    for instance in app.frames.all_instances():
        options[f"{app.store.label(instance)} — {app.store.label(app.frames.classes_of(instance)[0]) if app.frames.classes_of(instance) else ''}"] = str(instance)
    for cls in app.frames.frame_classes():
        options[f"{cls.label} (прототип)"] = str(cls.iri)
    return options


def rule_options(app: KnowledgeApp) -> dict[str, str]:
    return {f"{rule.rule_id}: {app.store.label(rule.scope) if rule.scope else '—'}": rule.rule_id for rule in app.engine.rules(only_active=False)}


def h(text: str, level: int = 3) -> None:
    st.markdown(f"{'#' * level} {text}")
