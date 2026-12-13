"""Проверка сборки HTML-графа: ширина, переносы подписей, масштаб."""
from __future__ import annotations

from gaussurg.ui.common import _wrap_label, build_graph_html


def _nodes() -> list[dict]:
    return [
        {
            "id": "a",
            "label": "Модуль поля гауссовых примитивов",
            "color": "#4C78E8",
        },
        {"id": "b", "label": "Рендерер", "color": "#3FA66A"},
    ]


def _edges() -> list[dict]:
    return [{"source": "a", "target": "b", "label": "создаёт"}]


def test_wrap_label_splits_long_text():
    text = _wrap_label("Модуль поля гауссовых примитивов", 16)
    assert "\n" in text
    assert max(len(line) for line in text.split("\n")) <= 17


def test_graph_html_is_responsive_and_large():
    html = build_graph_html(_nodes(), _edges(), font_size=20, show_edge_labels=True)
    assert 'width: 100%' in html
    assert "network.moveTo" in html
    assert '\\"size\\": 20' in html or '"size": 20' in html
    # подпись узла перенесена по словам (в JSON это экранированный \n)
    escaped = "Модуль".encode("unicode_escape").decode()
    assert "\\n" in html
    assert "Модуль" in html or escaped in html


def test_edge_labels_can_be_hidden():
    html = build_graph_html(_nodes(), _edges(), show_edge_labels=False)
    assert '"size": 0' in html


def test_hierarchical_layout_is_requested():
    html = build_graph_html(_nodes(), _edges(), hierarchical=True, physics=True)
    assert '"hierarchical"' in html
    assert '"enabled": true' in html
