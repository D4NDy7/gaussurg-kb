"""Экран «Семантическая сеть»: граф по группам, карточка вершины,
поиск пути в ширину и в глубину, запросы по образцу, проверка сети."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from rdflib import URIRef

from ..config import GROUP_COLORS, GROUPS, SG
from ..semnet import SemanticNetwork
from .common import (
    concept_graph_data,
    concept_options,
    get_app,
    render_graph,
    show_issues,
    show_table,
    store,
)


def render() -> None:
    app = get_app()
    net: SemanticNetwork = app.semnet

    st.subheader("Семантическая сеть — взгляд бизнес-аналитика")
    st.caption(
        "Понятия системы SurgSplat: роли, цели, процессы, информационные и физические "
        "объекты, правила, система и внешние сервисы."
    )

    # ---------------- статистика ----------------
    concepts = net.concepts()
    links = net.links()
    by_group = {g: sum(1 for c in concepts if c.group == g) for g in GROUPS}
    cols = st.columns(len(GROUPS))
    for column, (group, title) in zip(cols, GROUPS.items()):
        column.metric(title, by_group[group])
    st.caption(f"Всего понятий: {len(concepts)} · связей: {len(links)} · типов отношений: {len(net.relations())}")

    tabs = st.tabs(
        ["Граф и фильтры", "Карточка понятия", "Поиск пути", "Запросы SPARQL", "Проверка сети", "Добавить"]
    )

    # ==================================================================
    # Граф
    # ==================================================================
    with tabs[0]:
        left, right = st.columns([3, 2])
        with left:
            groups = st.multiselect(
                "Группы понятий",
                options=list(GROUPS),
                default=list(GROUPS),
                format_func=lambda g: GROUPS[g],
                key="sem_groups",
            )
        with right:
            relation_labels = {
                spec.key: spec.label for spec in net.relations() if spec.range_kind == "concept"
            }
            selected_relations = st.multiselect(
                "Типы отношений",
                options=list(relation_labels),
                default=[
                    key
                    for key in ["isA", "instanceOf", "creates"]
                    if key in relation_labels
                ],
                format_func=lambda k, labels=relation_labels: labels.get(k, k),
                key="sem_relations",
            )

        data = concept_graph_data(app, groups, selected_relations)
        graph_left, graph_mid, graph_right, graph_far = st.columns([2, 2, 2, 2])
        spacing = graph_left.slider(
            "Расстояние между вершинами, px", 300, 1000, 680, 20, key="sem_spacing"
        )
        font_size = graph_mid.slider(
            "Размер подписей, pt", 12, 60, 30, 1, key="sem_font"
        )
        show_labels = graph_right.checkbox(
            "Подписи связей", value=False, key="sem_edge_labels"
        )
        graph_height = graph_far.slider(
            "Высота графа, px", 420, 1000, 1000, 10, key="sem_height"
        )
        selected = render_graph(
            data["nodes"],
            data["edges"],
            height=graph_height,
            spring_length=spacing,
            show_edge_labels=show_labels,
            font_size=font_size,
            key="sem_graph",
        )
        st.caption(
            f"Вершин: {len(data['nodes'])} · связей: {len(data['edges'])}. "
            "Если подписи мелкие — увеличьте «Размер подписей» и «Масштаб»; "
            "если граф плотный — увеличьте расстояние, выключите подписи связей и "
            "оставьте 2–3 типа отношений. Колесо мыши — масштаб, перетаскивание — сдвиг."
        )
        if selected:
            st.session_state["sem_selected"] = selected

    # ==================================================================
    # Карточка понятия
    # ==================================================================
    with tabs[1]:
        options = concept_options(app)
        default_label = None
        if st.session_state.get("sem_selected"):
            for label, iri in options.items():
                if iri.endswith("#" + st.session_state["sem_selected"]):
                    default_label = label
                    break
        labels = list(options)
        index = labels.index(default_label) if default_label in labels else 0
        chosen = st.selectbox("Понятие", labels, index=index, key="sem_concept")
        iri = URIRef(options[chosen])
        info = net.describe(iri)

        st.markdown(f"#### {info['concept'].label}")
        st.markdown(
            f"**Группа:** {info['concept'].group_title}  \n"
            f"**Определение:** {info['concept'].definition or '—'}"
        )
        ancestors = info["ancestors"]
        if ancestors:
            st.caption(
                "Иерархия «является»: "
                + " → ".join(f"{label} ({depth})" for label, depth in ancestors)
            )

        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**Собственные свойства**")
            show_table(
                [
                    {"Отношение": row["predicate"], "Значение": row["object"]}
                    for row in info["own"]
                ]
            )
        with col2:
            st.markdown("**Унаследовано по «является»**")
            show_table(
                [
                    {
                        "Отношение": row["predicate"],
                        "Значение": row["object"],
                        "От какого понятия": row["from"],
                        "Глубина": row["depth"],
                    }
                    for row in info["inherited"]
                ]
            )
        if info["incoming"]:
            st.markdown("**Входящие связи**")
            show_table(
                [
                    {"Откуда": row["subject"], "Отношение": row["predicate"]}
                    for row in info["incoming"]
                ]
            )

        frame_iri = store().one(iri, URIRef("http://example.org/gaussurg#frame"))
        if frame_iri is not None:
            if st.button(
                f"Перейти к фрейму «{store().label(frame_iri)}»",
                width="stretch",
            ):
                st.session_state["frames_selected"] = str(frame_iri)
                st.session_state["nav_target"] = "Фреймы"
                st.rerun()

    # ==================================================================
    # Поиск пути
    # ==================================================================
    with tabs[2]:
        options = concept_options(app)
        labels = list(options)
        col1, col2, col3 = st.columns([2, 2, 1])
        start_label = col1.selectbox("От понятия", labels, index=0, key="path_start")
        goal_label = col2.selectbox("К понятию", labels, index=min(5, len(labels) - 1), key="path_goal")
        method = col3.radio("Метод", ["bfs", "dfs"], format_func=lambda m: "в ширину" if m == "bfs" else "в глубину", key="path_method")

        if st.button("Найти путь", type="primary"):
            result = net.find_path(
                URIRef(options[start_label]), URIRef(options[goal_label]), method
            )
            st.session_state["path_result"] = {
                "found": result.found,
                "visited": result.visited,
                "path": result.path,
                "edges": result.edges,
                "method": result.method,
            }

        stored = st.session_state.get("path_result")
        if stored:
            if stored["found"]:
                st.success("Путь найден: " + " → ".join(stored["path"]))
                if stored["edges"]:
                    show_table(
                        [
                            {"Шаг": i + 1, "Откуда": s, "Связь": p, "Куда": o}
                            for i, (s, p, o) in enumerate(stored["edges"])
                        ]
                    )
            else:
                st.error("Путь не найден")
            st.markdown(f"**Порядок обхода вершин ({len(stored['visited'])}):**")
            st.write(" → ".join(stored["visited"]))

            data = concept_graph_data(app, list(GROUPS), [], visited=stored["visited"])
            render_graph(
                data["nodes"],
                data["edges"],
                height=480,
                spring_length=560,
                key="path_graph",
            )

        st.caption(
            "Поиск в ширину и в глубину реализован вручную в модуле gaussurg/semnet.py: "
            "обе функции возвращают порядок обхода вершин, а не только путь."
        )

    # ==================================================================
    # Запросы по образцу
    # ==================================================================
    with tabs[3]:
        templates = net.query_templates()
        template = st.selectbox(
            "Запрос по образцу",
            templates,
            format_func=lambda t: t["title"],
            key="sparql_template",
        )
        st.caption(template["question"])
        query = st.text_area("SPARQL", value=template["sparql"], height=170, key="sparql_text")
        if st.button("Выполнить запрос", type="primary"):
            try:
                rows = app.store.select(query)
                st.session_state["sparql_rows"] = rows
                st.session_state["sparql_error"] = ""
            except Exception as exc:  # noqa: BLE001 - текст ошибки показываем целиком
                st.session_state["sparql_rows"] = []
                st.session_state["sparql_error"] = str(exc)
        if st.session_state.get("sparql_error"):
            st.error(st.session_state["sparql_error"])
        rows = st.session_state.get("sparql_rows") or []
        if rows:
            show_table(
                [
                    {key: app.store.label(value) for key, value in row.items()}
                    for row in rows
                ]
            )
        elif not st.session_state.get("sparql_error"):
            st.info("Запрос ещё не выполнялся.")

    # ==================================================================
    # Проверка
    # ==================================================================
    with tabs[4]:
        if st.button("Проверить сеть", type="primary"):
            st.session_state["sem_issues"] = net.validate()
        issues = st.session_state.get("sem_issues")
        if issues is not None:
            show_issues(issues)
        st.caption(
            "Проверяются: неизвестные словарю отношения, связи между понятиями не тех групп, "
            "циклы в иерархии «является», изолированные вершины и дубликаты."
        )

    # ==================================================================
    # Добавление
    # ==================================================================
    with tabs[5]:
        left, right = st.columns(2)
        with left:
            st.markdown("**Новая вершина**")
            with st.form("add_concept"):
                label = st.text_input("Имя понятия", placeholder="Например: Оператор роботизированной стойки")
                group = st.selectbox(
                    "Группа", list(GROUPS), format_func=lambda g: GROUPS[g]
                )
                definition = st.text_area("Определение своими словами", height=90)
                parent_options = {"— нет —": None}
                parent_options.update(concept_options(app))
                parent_label = st.selectbox("Родитель по «является»", list(parent_options))
                make_frame = st.checkbox("Создать соответствующий фрейм-прототип", value=True)
                submitted = st.form_submit_button("Добавить вершину", type="primary")
            if submitted:
                parent = (
                    URIRef(parent_options[parent_label])
                    if parent_options[parent_label]
                    else None
                )
                try:
                    if make_frame:
                        concept, frame_cls = app.add_concept_with_frame(
                            label, group, definition, parent
                        )
                        message = (
                            f"Вершина «{label}» и фрейм «{store().label(frame_cls)}» созданы"
                        )
                    else:
                        app.add_concept(label, group, definition, parent)
                        message = f"Вершина «{label}» создана"
                    app.rebuild(f"добавлена вершина «{label}»")
                    st.success(message)
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(str(exc))

        with right:
            st.markdown("**Новая связь**")
            options = concept_options(app)
            labels = list(options)
            with st.form("add_relation"):
                source_label = st.selectbox("От понятия", labels, key="rel_src")
                relation_choices = {spec.label: spec.iri for spec in net.relations()}
                relation_label = st.selectbox("Отношение", list(relation_choices), key="rel_type")
                target_label = st.selectbox("К понятию", labels, index=min(3, len(labels) - 1), key="rel_dst")
                submitted = st.form_submit_button("Добавить связь", type="primary")
            if submitted:
                ok, problems = app.add_relation(
                    URIRef(options[source_label]),
                    relation_choices[relation_label],
                    URIRef(options[target_label]),
                )
                if ok:
                    app.rebuild(f"добавлена связь «{relation_label}»")
                    st.success("Связь добавлена и проверена по словарю отношений")
                    st.rerun()
                else:
                    st.error("Связь отклонена: " + "; ".join(problems))
            st.caption(
                "Словарь отношений задаёт для каждой связи группы области определения и "
                "области значений, обратное имя и транзитивность."
            )

        st.divider()
        st.markdown("**Удаление вершины**")
        delete_options = concept_options(app)
        if not delete_options:
            st.info("Понятий нет.")
        else:
            chosen = st.selectbox(
                "Удаляемая вершина", list(delete_options), key="del_concept"
            )
            concept_iri = URIRef(delete_options[chosen])
            incoming = app.store.dangling_references(concept_iri)
            linked = app.store.one(concept_iri, SG.frame)
            st.warning(
                f"На вершину ссылаются {len(incoming)} триплетов. "
                "Вместе с вершиной будут удалены все эти ссылки"
                + (
                    f" и фрейм-прототип «{store().label(linked)}»."
                    if linked is not None
                    else "."
                )
            )
            if incoming:
                show_table(
                    [
                        {
                            "Откуда": store().label(s),
                            "Связь": store().label(p),
                            "Куда": store().label(o),
                        }
                        for s, p, o in incoming[:15]
                    ]
                )
            confirm = st.checkbox(
                "Подтверждаю удаление вершины и всех ссылок на неё",
                key="del_concept_confirm",
            )
            if st.button(
                "Удалить вершину",
                type="secondary",
                disabled=not confirm,
                key="del_concept_button",
            ):
                try:
                    report = app.delete_concept(concept_iri)
                    app.rebuild(f"удалена вершина «{report['label']}»")
                    st.success(f"Вершина «{report['label']}» удалена")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(str(exc))

    st.divider()
    report = app.last_rebuild
    if report:
        st.markdown("**Порядок перестроения после последнего изменения**")
        show_table([step.as_row() for step in report])
