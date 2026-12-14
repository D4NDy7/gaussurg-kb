"""Сборка интерфейса: навигация, общая панель «Что изменилось», служебные действия."""
from __future__ import annotations

import streamlit as st

from ..config import GROUPS, KB_DIR, LOG_DIR
from .common import change_panel, get_app, reset_app, show_table
from .screen_frames import render as render_frames
from .screen_rules import render as render_rules
from .screen_scenarios import render as render_scenarios
from .screen_semnet import render as render_semnet

SCREENS = {
    "Семантическая сеть": render_semnet,
    "Фреймы": render_frames,
    "Сценарии": render_scenarios,
    "Правила и вывод": render_rules,
}


def main() -> None:
    st.set_page_config(
        page_title="GaussSurg KB — база знаний SurgSplat",
        page_icon="🧠",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    app = get_app()

    # Переход по кнопке «показать в другой модели»: значение применяется
    # до создания виджета навигации.
    if "nav_target" in st.session_state:
        st.session_state.nav = st.session_state.pop("nav_target")

    with st.sidebar:
        st.title("🧠 GaussSurg KB")
        st.caption(
            "Прототип базы знаний по теме НИР: программная система на основе "
            "пространственных гауссовых функций для алгоритмов постобработки видеопотока."
        )
        st.radio(
            "Экран",
            list(SCREENS),
            key="nav",
        )
        st.divider()
        stats = app.stats()
        st.markdown("**Состояние базы знаний**")
        st.caption(
            f"понятий {stats['понятий']} · связей {stats['связей']} · "
            f"правил {stats['правил']} · фреймов {stats['фреймов']} · "
            f"триплетов {stats['триплетов']}"
        )
        app.author = st.text_input("Автор изменений", value=app.author)
        st.caption(f"База знаний: `{KB_DIR}`")
        col1, col2 = st.columns(2)
        if col1.button("Перечитать БЗ", width="stretch"):
            app.reload()
            st.rerun()
        if col2.button("Сохранить", width="stretch"):
            app.save_all()
            st.success("Все именованные графы сохранены в Turtle")
        if st.button("Проверить SHACL и расхождения", width="stretch"):
            ok, messages, _ = app.frames.validate()
            st.session_state["global_shacl"] = (ok, messages)
            st.session_state["global_mismatch"] = app.mismatches()
        ok_messages = st.session_state.get("global_shacl")
        if ok_messages is not None:
            ok, messages = ok_messages
            if ok:
                st.success("SHACL: нарушений нет")
            else:
                st.error(f"SHACL: {len(messages)} нарушений")
        mismatches = st.session_state.get("global_mismatch")
        if mismatches:
            st.warning(f"Расхождений между моделями: {len(mismatches)}")
        st.divider()
        with st.expander("Состав базы знаний", expanded=False):
            for group, title in GROUPS.items():
                count = sum(1 for c in app.semnet.concepts(group=group))
                st.caption(f"{title}: {count}")
            st.caption(f"Журналы: `{LOG_DIR}`")

    left, right = st.columns([3.2, 1], gap="large")
    with left:
        st.caption(
            "Дисциплина «Представление знаний в киберфизических системах» · "
            "семестровый проект · 2026/2027"
        )
        SCREENS[st.session_state.nav]()
    with right:
        change_panel(app, limit=10)
        st.divider()
        mismatches = st.session_state.get("global_mismatch")
        if mismatches:
            st.markdown("**Расхождения моделей**")
            show_table(mismatches)
            if st.button("Убрать из панели", width="stretch"):
                st.session_state.pop("global_mismatch", None)
                st.rerun()
