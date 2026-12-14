"""Экран «Фреймы»: AKO-дерево, карточка фрейма в форме методички,
создание экземпляра, изменение слота, удаление, ризонер, SPARQL."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from rdflib import URIRef

from ..config import SG
from .common import (
    get_app,
    render_graph,
    show_table,
    store,
)


def render() -> None:
    app = get_app()
    frames = app.frames

    st.subheader("Фреймовая модель — взгляд проектировщика")
    st.caption(
        "Стадии контура, артефакты прогона и версии модели как фреймы RDF: "
        "слоты с указателями U/S/R/O, демоны и присоединённые процедуры."
    )

    tree = frames.class_tree()
    class_options: dict[str, URIRef] = {}

    def walk(nodes: list[dict], depth: int = 0) -> list[dict]:
        rows = []
        for node in nodes:
            prefix = "&nbsp;&nbsp;&nbsp;&nbsp;" * depth
            class_options[node["label"]] = node["iri"]
            rows.append(
                {
                    "Класс": f"{prefix}{node['label']}",
                    "Вид": node["kind"],
                    "Экземпляров": node["instances"],
                    "AKO": "—" if depth == 0 else "унаследован",
                }
            )
            rows.extend(walk(node["children"], depth + 1))
        return rows

    tabs = st.tabs(["Дерево и карточка", "Создать экземпляр", "Изменить слот", "Удалить фрейм", "Запросы SPARQL", "Граф фреймов"])

    # ==================================================================
    with tabs[0]:
        left, right = st.columns([1, 2])
        with left.container(height="stretch"):
            st.markdown("**Дерево классов по AKO**")
            st.caption(
                f"Классов: {len(frames.frame_classes())} · "
                f"экземпляров: {len(frames.all_instances())}"
            )
            show_table(walk(tree), height="stretch")

        with right.container(height="stretch"):
            labels = list(class_options)
            default = None
            if st.session_state.get("frames_selected"):
                for label, iri in class_options.items():
                    if str(iri).endswith("#" + st.session_state["frames_selected"].rsplit("#", 1)[-1]):
                        default = label
                        break
            index = labels.index(default) if default in labels else 0
            chosen_class = st.selectbox("Класс-прототип", labels, index=index, key="frames_class")
            cls_iri = class_options[chosen_class]
            instances = frames.instances_of(cls_iri)
            instance_labels = {"— прототип (карточка класса) —": None}
            instance_labels.update(
                {
                    f"{store().label(instance)} (экз.)": instance
                    for instance in instances
                }
            )

            default_instance = None
            if st.session_state.get("frames_selected"):
                for label, iri in instance_labels.items():
                    if iri is not None and str(iri) == st.session_state["frames_selected"]:
                        default_instance = label
            options = list(instance_labels)
            idx = options.index(default_instance) if default_instance in options else 0
            chosen_instance = st.selectbox("Фрейм", options, index=idx, key="frames_instance")
            target = instance_labels[chosen_instance] or cls_iri

            card = frames.frame_card(target)
            st.markdown(f"#### {store().label(target)}")
            st.caption(
                "Карточка в форме методички: слот, значение, тип, указатель наследования, "
                "способ получения, демон и откуда пришло значение."
            )
            show_table(
                [
                    {
                        "Слот": row.slot,
                        "Значение": row.value,
                        "Тип": row.type_label,
                        "Насл.": row.pointer,
                        "Способ получения": row.acquisition,
                        "Демон": row.demon,
                        "Откуда": row.origin,
                    }
                    for row in card
                ]
            )
            meta = {
                "Дата создания": store().one(target, SG.created, "—"),
                "Автор последнего изменения": store().one(target, SG.lastModifiedBy, "—"),
                "Время изменения": store().one(target, SG.lastModifiedAt, "—"),
                "Классы (явные)": ", ".join(
                    store().label(cls) for cls in frames.classes_of(target)
                )
                or "—",
            }
            st.caption(" · ".join(f"{key}: {value}" for key, value in meta.items()))

            semantic = store().one(target, SG.semanticConcept)
            if semantic is not None:
                if st.button(
                    f"Показать в семантической сети: «{store().label(semantic)}»",
                    width="stretch",
                ):
                    st.session_state["sem_selected"] = str(semantic).rsplit("#", 1)[-1]
                    st.session_state["nav_target"] = "Семантическая сеть"
                    st.rerun()

            col_a, col_b = st.columns(2)
            if col_a.button("Пересчитать классы ризонером owlrl", width="stretch"):
                inferred = app.infer_types()
                st.success(f"Ризонер добавил выводов: {len(inferred)}")
            if col_b.button("Проверить SHACL", width="stretch"):
                ok, messages, _ = frames.validate()
                if ok:
                    st.success("Все фреймы соответствуют формам SHACL")
                else:
                    st.error("; ".join(messages[:6]))

    # ==================================================================
    with tabs[1]:
        labels = list(class_options)
        chosen_class = st.selectbox("Класс нового экземпляра", labels, key="new_cls")
        cls_iri = class_options[chosen_class]
        slots = frames.slots_of(cls_iri)
        st.caption(
            "Форма строится из слотов класса и форм SHACL: обязательный слот "
            "нельзя пропустить, значение проверяется до сохранения."
        )
        with st.form("create_instance"):
            label = st.text_input("Имя экземпляра", placeholder="Например: Модель v4")
            values: dict[URIRef, str] = {}
            for slot in slots:
                bounds = frames.shacl_bounds(slot.iri)
                hint = ""
                if bounds.get("min") is not None or bounds.get("max") is not None:
                    hint = f" (диапазон {bounds.get('min', '−∞')}…{bounds.get('max', '+∞')})"
                if bounds.get("min_count"):
                    hint += " · обязательный"
                if slot.kind == "object" and slot.range_iri is not None:
                    candidates = frames.instances_of(URIRef(str(slot.range_iri)))
                    options = ["—"] + [store().label(c) for c in candidates]
                    choice = st.selectbox(
                        f"{slot.label}{hint}", options, key=f"new_{slot.key}"
                    )
                    if choice != "—":
                        values[slot.iri] = choice
                else:
                    text = st.text_input(
                        f"{slot.label}{hint}",
                        value=str(slot.default) if slot.default is not None else "",
                        key=f"new_{slot.key}",
                    )
                    if text:
                        values[slot.iri] = text
            submitted = st.form_submit_button("Создать экземпляр", type="primary")
        if submitted:
            iri, messages = app.add_instance(cls_iri, label, values)
            if iri is None:
                st.error("SHACL не пропустил экземпляр: " + "; ".join(messages))
            else:
                app.rebuild(f"добавлен фрейм-экземпляр «{label}»")
                st.session_state["frames_selected"] = str(iri)
                st.success(f"Экземпляр «{label}» создан, наследование и демоны пересчитаны")
                st.rerun()

    # ==================================================================
    with tabs[2]:
        instance_options = {
            f"{store().label(instance)}": instance for instance in frames.all_instances()
        }
        if not instance_options:
            st.info("Экземпляров нет.")
        else:
            chosen = st.selectbox("Фрейм", list(instance_options), key="edit_frame")
            frame_iri = instance_options[chosen]
            classes = frames.classes_of(frame_iri)
            slots = frames.slots_of(classes[0]) if classes else []
            slot_labels = {slot.label: slot for slot in slots}
            chosen_slot = st.selectbox("Слот", list(slot_labels), key="edit_slot")
            slot = slot_labels[chosen_slot]
            current = ", ".join(str(v) for v in store().frames.objects(frame_iri, slot.iri)) or "—"
            st.caption(
                f"Текущее значение: {current} · тип: {slot.range_label} · "
                f"указатель: {slot.pointer} · демон: {', '.join(d for d in slot.demons if d) or '—'}"
            )
            value = st.text_input("Новое значение", key="edit_value")
            if st.button("Сохранить значение", type="primary"):
                ok, messages = app.set_slot(frame_iri, slot.iri, value)
                if not ok:
                    st.error("Изменение отклонено формой SHACL: " + "; ".join(messages))
                else:
                    app.rebuild(f"изменён слот «{chosen_slot}»")
                    st.success("Значение сохранено, демоны и вывод пересчитаны")
                    st.rerun()
            st.caption(
                "Например, порог min_delta вне диапазона 0–1 или число итераций вне "
                "1000–100000 отклоняются, и значение не сохраняется."
            )

    # ==================================================================
    with tabs[3]:
        instance_options = {
            f"{store().label(instance)}": instance for instance in frames.all_instances()
        }
        if not instance_options:
            st.info("Экземпляров нет.")
        else:
            chosen = st.selectbox("Удаляемый фрейм", list(instance_options), key="del_frame")
            frame_iri = instance_options[chosen]
            report = frames.delete_frame(frame_iri)
            st.warning(
                f"На фрейм ссылаются {len(report['incoming'])} триплетов, "
                f"зависимых узлов: {len(report['dependents'])}"
            )
            show_table(
                [
                    {
                        "Откуда": store().label(s),
                        "Связь": store().label(p),
                        "Куда": store().label(o),
                    }
                    for s, p, o in report["incoming"][:15]
                ]
            )
            cascade = st.checkbox("Удалить вместе с зависимыми ссылками (каскадно)")
            col_a, col_b = st.columns(2)
            if col_a.button("Удалить фрейм", type="secondary"):
                app.delete_frame(frame_iri, cascade=cascade)
                app.rebuild("удалён фрейм")
                st.success("Фрейм удалён, IF-REMOVED отработал")
                st.rerun()
            if col_b.button("Отменить удаление", width="stretch"):
                st.info("Удаление отменено, база знаний не изменилась")

    # ==================================================================
    with tabs[4]:
        templates = frames.query_templates()
        template = st.selectbox(
            "Запрос к фреймам",
            templates,
            format_func=lambda t: t["title"],
            key="frames_sparql_tpl",
        )
        query = st.text_area("SPARQL", value=template["sparql"], height=170, key="frames_sparql")
        if st.button("Выполнить", type="primary"):
            try:
                rows = store().select(query)
                st.session_state["frames_rows"] = [
                    {key: store().label(value) for key, value in row.items()}
                    for row in rows
                ]
                st.session_state["frames_err"] = ""
            except Exception as exc:  # noqa: BLE001
                st.session_state["frames_rows"] = []
                st.session_state["frames_err"] = str(exc)
        if st.session_state.get("frames_err"):
            st.error(st.session_state["frames_err"])
        if st.session_state.get("frames_rows"):
            show_table(st.session_state["frames_rows"])
        elif not st.session_state.get("frames_err"):
            st.info("Запрос ещё не выполнялся.")

    # ==================================================================
    with tabs[5]:
        branch_options = {
            "Стадии контура": SG.Stage,
            "Артефакты прогона": SG.Artifact,
            "Модули системы": SG.SystemModule,
            "Роли участников": SG.ParticipantRole,
            "Физические устройства": SG.PhysicalDevice,
            "Все классы": None,
        }
        control_left, control_mid, control_right = st.columns([2, 2, 1])
        branch_label = control_left.selectbox(
            "Ветвь AKO (чтобы граф не растягивался)",
            list(branch_options),
            key="frames_branch",
        )
        font_size = control_mid.slider(
            "Размер подписей, pt", 12, 60, 30, 1, key="frames_font"
        )
        include_instances = control_right.checkbox(
            "Экземпляры",
            value=False,
            key="frames_show_instances",
        )
        data = frames.graph_data(
            include_instances=include_instances,
            root=branch_options[branch_label],
        )
        spacing = st.slider(
            "Расстояние между фреймами, px", 120, 1000, 550, 10,
            key="frames_spacing",
        )
        node = render_graph(
            data["nodes"],
            data["edges"],
            height=720,
            hierarchical=True,
            spring_length=spacing,
            font_size=font_size,
            level_separation=170,
            node_spacing=max(70, spacing // 2),
            key="frames_graph",
        )
        st.caption(
            "Сплошные дуги — AKO (rdfs:subClassOf), пунктирные — принадлежность "
            "экземпляра классу, подписанные — свойства-связи между фреймами."
        )
        if node:
            st.session_state["frames_selected"] = node

    st.divider()
    if app.last_rebuild:
        st.markdown("**Порядок перестроения после последнего изменения**")
        show_table([step.as_row() for step in app.last_rebuild])
