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
def _wrap_label(text: str, width: int = 16) -> str:
    """Разбить длинную подпись на строки, чтобы текст не наезжал на соседей."""
    import textwrap

    words = textwrap.wrap(text, width=width, break_long_words=True)
    if len(words) > 3:
        words = words[:3]
        words[-1] = words[-1].rstrip(" .,;:") + "…"
    return "\n".join(words)


def render_graph(
    nodes: list[dict],
    edges: list[dict],
    *,
    height: int = 620,
    physics: bool = True,
    hierarchical: bool = False,
    directed: bool = True,
    key: str = "graph",
    spring_length: int = 620,
    show_edge_labels: bool = False,
    width: int | None = None,
    level_separation: int = 220,
    node_spacing: int = 260,
) -> Any:
    """Нарисовать граф во всю ширину колонки.

    Используется vis-network через pyvis с встроенным (не CDN) движком:
    контейнер растягивается на 100% ширины колонки до панели «Что изменилось»,
    подписи переносятся по словам, а расстояние между вершинами задаётся
    параметром spring_length.
    """
    import json

    import streamlit.components.v1 as components
    from pyvis.network import Network

    if not nodes:
        st.info("Нет вершин для отображения: измените фильтры.")
        return None

    options: dict[str, Any] = {
        "autoResize": True,
        "physics": {
            "enabled": physics and not hierarchical,
            "solver": "barnesHut",
            "barnesHut": {
                "gravitationalConstant": -26000,
                "centralGravity": 0.05,
                "springLength": spring_length,
                "springConstant": 0.01,
                "damping": 0.16,
                "avoidOverlap": 1.0,
            },
            "stabilization": {"enabled": True, "iterations": 1200, "fit": True},
            "minVelocity": 0.4,
        },
        "layout": {
            "hierarchical": {
                "enabled": hierarchical,
                "direction": "UD",
                "levelSeparation": level_separation,
                "nodeSpacing": node_spacing,
                "treeSpacing": max(node_spacing, 320),
                "sortMethod": "directed",
                "blockShifting": True,
                "edgeMinimization": True,
            }
        },
        "nodes": {
            "shape": "box",
            "margin": {"top": 10, "bottom": 10, "left": 14, "right": 14},
            "borderWidth": 1,
            "font": {
                "size": 13,
                "face": "DejaVu Sans, Arial",
                "strokeWidth": 0,
                "align": "center",
            },
            "widthConstraint": {"maximum": 190},
            "chosen": {"node": True},
        },
        "edges": {
            "smooth": {"enabled": False},
            "color": {"opacity": 0.45, "highlight": "#2F5FD0"},
            "width": 1,
            "arrows": {"to": {"enabled": directed, "scaleFactor": 0.6}},
            "font": {
                "size": 11,
                "face": "DejaVu Sans, Arial",
                "color": "#2F3B4A",
                "background": "rgba(255,255,255,0.85)",
                "align": "middle",
                "strokeWidth": 0,
            },
        },
        "interaction": {
            "hover": True,
            "hoverConnectedEdges": True,
            "navigationButtons": True,
            "tooltipDelay": 120,
            "zoomView": True,
            "dragView": True,
            "dragNodes": True,
        },
    }
    if not show_edge_labels:
        options["edges"]["font"]["size"] = 0

    net = Network(
        height=f"{height}px",
        width="100%",
        directed=directed,
        bgcolor="#FFFFFF",
        font_color="#1F2430",
        cdn_resources="in_line",
    )
    net.set_options(json.dumps(options))
    for node in nodes:
        label = node.get("label", node["id"])
        net.add_node(
            node["id"],
            label=_wrap_label(label),
            title=node.get("title") or label,
            color=node.get("color") or "#97C2FC",
            shape=node.get("shape", "box"),
            size=node.get("size", 16),
            font={"size": 13, "face": "DejaVu Sans, Arial"},
        )
    for edge in edges:
        net.add_edge(
            edge["source"],
            edge["target"],
            label=edge.get("label", "") if show_edge_labels else "",
            title=edge.get("label", ""),
            color=edge.get("color", "#9AA4AF"),
            dashes=bool(edge.get("dashes")),
        )
    html = net.generate_html()
    components.html(html, height=height + 24, scrolling=False)
    return None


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
