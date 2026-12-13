"""Сборка РПЗ в формате DOCX по бланку кафедры ИУ-1.

Бланк `docs/_шаблон_РПЗ.docx` сохраняет титульный лист и лист задания;
содержимое записки (`docs/пояснительная_записка.md`) переносится в документ
с оформлением по требованиям бланка: Times New Roman 14, интервал 1,5,
абзацный отступ 1,25 см, подписи таблиц и рисунков, листинги Courier New.

Запуск: python scripts/build_docx.py
"""
from __future__ import annotations

import re
from pathlib import Path

import docx
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "docs" / "_шаблон_РПЗ.docx"
MD = ROOT / "docs" / "пояснительная_записка.md"
OUT = ROOT / "docs" / "пояснительная_записка.docx"

FONT = "Times New Roman"
MONO = "Courier New"

THEME_LINES = [
    "Прототип базы знаний",
    "MLOps-контура SurgSplat",
    "для трёхмерной реконструкции",
    "операционного поля",
]
THEME = " ".join(THEME_LINES)
GROUP = "ИУ12-31М"
STUDENT = "Недорезов П.И."
SUPERVISOR = "И.О. Фамилия"
DATE = "13/12/2026"
DISCIPLINE = "Представление знаний в киберфизических системах"

TABLE_CAPTIONS = {
    1: "Примеры терминов глоссария",
    2: "Семейства отношений и выполнение требований задания",
    3: "Группы понятий семантической сети",
    4: "Пять видов запросов к сети",
    5: "Сравнение поиска в ширину и в глубину",
    6: "Виды фреймов и минимальные требования",
    7: "Карточка фрейма «Обучение Free-SurGS»",
    8: "Формы SHACL фреймовой модели",
    9: "Демоны и присоединённые процедуры",
    10: "Слоты поля гауссовых примитивов",
    11: "Сцены сценария «Сквозной прогон эксперимента»",
    12: "Сцены сценария «Реконструкция и клиническая приёмка кейса»",
    13: "Правила базы продукций (фрагмент)",
    14: "Объяснение вывода для версии v3",
    15: "Соответствие моделей",
    16: "Именованные графы базы знаний",
}

LISTING_CAPTIONS = {
    1: "Отношение «предшествует» в словаре отношений",
    2: "Фрагмент фреймовой модели в формате Turtle",
    3: "Отказ формы SHACL при значении вне диапазона",
    4: "Журнал исполнения сценария контура",
    5: "Журнал исполнения сценария метода",
    6: "Ядро правила R15 на SPARQL Update",
    7: "Порядок срабатывания правил прямого вывода",
    8: "Рекомендации по итогам вывода",
    9: "Запуск приложения и проверка",
}

FIGURE_CAPTIONS = {
    "fig1_semantic_fragment.png": "Фрагмент семантической сети SurgSplat: стадии контура, артефакты, участники и норматив",
    "fig2_ako_tree.png": "Иерархия AKO фреймовой модели",
    "fig3_scenario.png": "Фрейм-сценарий «Сквозной прогон эксперимента»",
    "fig4_metrics.png": "Метрики полного профиля cholec80-full по сетке 5000 итераций",
    "fig5_control_e3.png": "Эксперимент E3: кэш сокращает пик задержки и время восстановления",
    "fig6_screens.png": "Четыре экрана приложения и панель «Что изменилось»",
    "fig7_clinical_scenario.png": "Фрейм-сценарий «Реконструкция и клиническая приёмка кейса»",
}


# ======================================================================
# Вспомогательные функции оформления
# ======================================================================
def set_run(run, size: int = 14, bold: bool = False, mono: bool = False) -> None:
    run.font.name = MONO if mono else FONT
    run.font.size = Pt(size)
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), MONO if mono else FONT)
    rfonts.set(qn("w:hAnsi"), MONO if mono else FONT)


def paragraph(
    doc,
    text: str = "",
    *,
    align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    indent: float = 1.25,
    spacing: float = 1.5,
    before: float = 0,
    after: float = 0,
    size: int = 14,
    bold: bool = False,
    keep_next: bool = False,
    mono: bool = False,
):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.alignment = align
    pf.first_line_indent = Cm(indent)
    pf.line_spacing = spacing
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.keep_with_next = keep_next
    if text:
        add_inline(p, text, size=size, bold=bold, mono=mono)
    return p


def add_inline(p, text: str, *, size: int = 14, bold: bool = False, mono: bool = False) -> None:
    """Добавить текст с простой разметкой **жирный**, *курсив*, `код`."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    tokens = re.split(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)", text)
    for token in tokens:
        if not token:
            continue
        if token.startswith("**") and token.endswith("**") and len(token) > 4:
            run = p.add_run(token[2:-2])
            set_run(run, size=size, bold=True)
        elif token.startswith("`") and token.endswith("`") and len(token) > 2:
            run = p.add_run(token[1:-1])
            set_run(run, size=max(10, size - 2), mono=True)
        elif token.startswith("*") and token.endswith("*") and len(token) > 2:
            run = p.add_run(token[1:-1])
            set_run(run, size=size)
            run.italic = True
        else:
            run = p.add_run(token)
            set_run(run, size=size, bold=bold, mono=mono)


def heading(doc, text: str, level: int, *, page_break: bool = False):
    h = doc.add_heading("", level=level)
    pf = h.paragraph_format
    pf.page_break_before = page_break
    pf.keep_with_next = True
    pf.line_spacing = 1.5
    pf.space_before = Pt(12 if level == 1 else 10)
    pf.space_after = Pt(8 if level == 1 else 6)
    pf.first_line_indent = Cm(0 if level == 1 else 1.25)
    pf.alignment = (
        WD_ALIGN_PARAGRAPH.CENTER if level == 1 else WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    run = h.add_run(text)
    set_run(run, size=14, bold=True)
    return h


def cell_text(cell, text: str, *, size: int = 12, bold: bool = False, center: bool = False) -> None:
    for extra in cell.paragraphs[1:]:
        extra._element.getparent().remove(extra._element)
    p = cell.paragraphs[0]
    for run in list(p.runs):
        run._element.getparent().remove(run._element)
    text = text.replace("**", "").replace("`", "")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
    pf = p.paragraph_format
    pf.first_line_indent = Cm(0)
    pf.line_spacing = 1.0
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    if text:
        run = p.add_run(text)
        set_run(run, size=size, bold=bold)


def field(paragraph_obj, instruction: str, placeholder: str = "") -> None:
    """Вставить поле Word: каждый элемент поля — в отдельном run."""
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run = paragraph_obj.add_run()
    run._r.append(begin)

    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {instruction} "
    run = paragraph_obj.add_run()
    run._r.append(instr)

    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    run = paragraph_obj.add_run()
    run._r.append(sep)

    run = paragraph_obj.add_run(placeholder)
    set_run(run, size=14)

    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run = paragraph_obj.add_run()
    run._r.append(end)


def simple_field(paragraph_obj, instruction: str) -> None:
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    fld.append(run)
    paragraph_obj._p.append(fld)


# ======================================================================
# Титульный лист и лист задания
# ======================================================================
def fill_front_matter(doc) -> None:
    tables = doc.tables
    # --- тема на титульном листе: четыре строки по центру
    theme_table = tables[3]
    for index, line in enumerate(THEME_LINES):
        row = theme_table.rows[index]
        cell_text(row.cells[0], line, size=18, bold=True, center=True)

    # --- студент
    student = tables[4]
    cell_text(student.rows[0].cells[1], GROUP, size=12, center=True)
    cell_text(student.rows[0].cells[3], DATE, size=12, center=True)
    cell_text(student.rows[0].cells[5], STUDENT, size=12, center=True)

    # --- научный руководитель
    supervisor = tables[5]
    cell_text(supervisor.rows[0].cells[1], DATE, size=12, center=True)
    cell_text(supervisor.rows[0].cells[3], SUPERVISOR, size=12, center=True)

    # --- дисциплина
    for p in doc.paragraphs:
        if p.text.strip().startswith("по название дисциплины"):
            for run in list(p.runs):
                run._element.getparent().remove(run._element)
            run = p.add_run(f"по дисциплине «{DISCIPLINE}»")
            set_run(run, size=16, bold=True)
            break

    # --- тема и сведения на листе задания
    task = tables[6]
    for cell in task.rows[0].cells:
        cell_text(cell, THEME, size=12, center=True)
    cell_text(task.rows[2].cells[0], f"Студент группы {GROUP}", size=12)
    cell_text(task.rows[3].cells[0], STUDENT, size=12)
    cell_text(task.rows[5].cells[1], "учебная", size=12)
    cell_text(task.rows[6].cells[1], "кафедра", size=12)

    # --- техническое задание
    tz = [
        "Провести обзор методов трёхмерной реконструкции операционного поля по "
        "моноскопическому видео и практик MLOps-управления экспериментами.",
        "Получить работающий прототип базы знаний: семантическая сеть, фреймовая "
        "модель, продукции и фрейм-сценарии в графе RDF, с перестроением при "
        "добавлении сущности без перезапуска.",
        "Провести эксперименты: проверить прямой и обратный вывод, исполнение "
        "сценариев, проверку SHACL и добавление сущности через интерфейс; оформить "
        "расчётно-пояснительную записку.",
    ]
    tz_table = tables[7]
    for index, row in enumerate(tz_table.rows):
        text = tz[index] if index < len(tz) else ""
        cell_text(row.cells[0], text, size=12)

    # --- оформление
    format_table = tables[8]
    cell_text(format_table.rows[0].cells[0],
              "Расчётно-пояснительная записка на листах формата А4.", size=12)
    cell_text(format_table.rows[1].cells[0],
              "Перечень графического (иллюстративного) материала: рисунки 1–5, "
              "схемы экранов приложения, графики метрик.", size=12)
    cell_text(format_table.rows[2].cells[0], "Презентация на слайдах.", size=12)

    # --- подписи
    signatures = tables[10]
    cell_text(signatures.rows[0].cells[2], DATE, size=12)
    cell_text(signatures.rows[0].cells[4], SUPERVISOR, size=12)
    cell_text(signatures.rows[3].cells[2], DATE, size=12)
    cell_text(signatures.rows[3].cells[4], STUDENT, size=12)


def delete_instructions(doc) -> None:
    """Удалить методические указания, оставив титульный лист и задание."""
    body = doc.element.body
    # первый абзац после подписей задания — АННОТАЦИЯ из методички
    start = None
    for p in doc.paragraphs:
        if p.text.strip().startswith("АННОТАЦИЯ"):
            start = p._element
            break
    if start is None:
        raise RuntimeError("не найден раздел АННОТАЦИЯ в бланке")
    node = start
    while node is not None:
        nxt = node.getnext()
        if node.tag.endswith("sectPr"):
            break
        body.remove(node)
        node = nxt

    # разрыв между титульным листом и заданием сохраняем, а разрыв перед
    # удалёнными указаниями убираем: остаются две секции — титул и задание
    breaks = []
    for paragraph_obj in doc.paragraphs:
        p_pr = paragraph_obj._p.pPr
        if p_pr is not None and p_pr.find(qn("w:sectPr")) is not None:
            breaks.append(p_pr)
    if len(breaks) > 1:
        sector = breaks[-1].find(qn("w:sectPr"))
        breaks[-1].remove(sector)


# ======================================================================
# Разбор Markdown и перенос в документ
# ======================================================================
def split_row(line: str) -> list[str]:
    cells: list[str] = []
    current: list[str] = []
    in_code = False
    i = 0
    while i < len(line):
        char = line[i]
        if char == "`":
            in_code = not in_code
            current.append(char)
        elif char == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            current.append("|")
            i += 1
        elif char == "|" and not in_code:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        i += 1
    cells.append("".join(current).strip())
    if cells and cells[0] == "":
        cells = cells[1:]
    if cells and cells[-1] == "":
        cells = cells[:-1]
    return cells


def is_separator(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-{2,}:?", cell.replace(" ", "")) for cell in cells if cell)


def parse_blocks(text: str):
    lines = text.splitlines()
    blocks = []
    i = 0
    paragraph_buffer: list[str] = []

    def flush():
        if paragraph_buffer:
            blocks.append(("p", " ".join(paragraph_buffer).strip()))
            paragraph_buffer.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            blocks.append(("code", "\n".join(code)))
            i += 1
            continue
        if stripped.startswith("!["):
            flush()
            match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", stripped)
            if match:
                blocks.append(("image", match.group(2), match.group(1)))
            i += 1
            continue
        if stripped.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i].strip()))
                i += 1
            blocks.append(("table", rows))
            continue
        if stripped.startswith("#"):
            flush()
            level = len(stripped) - len(stripped.lstrip("#"))
            blocks.append(("h", level, stripped[level:].strip()))
            i += 1
            continue
        if re.match(r"^[-*]\s+", stripped):
            flush()
            blocks.append(("li", re.sub(r"^[-*]\s+", "", stripped)))
            i += 1
            continue
        if re.match(r"^\d+\.\s+", stripped):
            flush()
            blocks.append(("ol", stripped))
            i += 1
            continue
        if stripped in {"---", "***", ""}:
            flush()
            i += 1
            continue
        if stripped.startswith(">"):
            flush()
            blocks.append(("p", stripped.lstrip("> ").strip()))
            i += 1
            continue
        paragraph_buffer.append(stripped)
        i += 1
    flush()
    return blocks


def normalize_heading(text: str) -> tuple[str, bool]:
    match = re.match(r"^(\d+(?:\.\d+)*)\.?\s+(.*)$", text)
    if match:
        return f"{match.group(1)} {match.group(2)}", True
    return text, False


class Builder:
    def __init__(self, doc, md_text: str) -> None:
        self.doc = doc
        blocks = parse_blocks(md_text)
        filtered = []
        skip = False
        for block in blocks:
            if block[0] == "h":
                if block[2].strip().startswith("Приложения"):
                    skip = True
                    continue
                skip = False
            if not skip:
                filtered.append(block)
        self.blocks = filtered
        self.table_no = 0
        self.figure_no = 0
        self.listing_no = 0
        self.first_heading = True
        self.last_text = ""
        self.last_was_text = False
        self.used_images: set[str] = set()

    def build(self, start_marker: str = "ПЕРЕЧЕНЬ ОБОЗНАЧЕНИЙ") -> None:
        started = False
        for block in self.blocks:
            kind = block[0]
            if kind == "h":
                _, level, text = block
                if not started:
                    if start_marker not in text:
                        continue
                    started = True
                title, _ = normalize_heading(text)
                if level <= 2:
                    heading(self.doc, title, 1, page_break=True)
                    self.first_heading = False
                else:
                    heading(self.doc, title, 2)
                self.last_text = title
                self.last_was_text = False
                continue
            if not started:
                continue
            if kind == "p":
                paragraph(self.doc, block[1])
                self.last_text = block[1]
                self.last_was_text = True
            elif kind == "li":
                paragraph(self.doc, "– " + block[1])
                self.last_text = block[1]
                self.last_was_text = True
            elif kind == "ol":
                paragraph(self.doc, block[1])
                self.last_text = block[1]
                self.last_was_text = True
            elif kind == "table":
                self.add_table(block[1])
            elif kind == "image":
                self.add_image(block[1], block[2])
            elif kind == "code":
                self.add_code(block[1])

    # ------------------------------------------------------------------
    def add_table(self, rows: list[list[str]]) -> None:
        rows = [row for row in rows if not is_separator(row)]
        if not rows:
            return
        width = max(len(row) for row in rows)
        self.table_no += 1
        caption = TABLE_CAPTIONS.get(self.table_no, "Данные")
        paragraph(
            self.doc,
            f"Таблица {self.table_no} — {caption}",
            align=WD_ALIGN_PARAGRAPH.LEFT,
            indent=0,
            spacing=1.0,
            before=6,
            after=6,
            size=14,
            keep_next=True,
        )
        table = self.doc.add_table(rows=len(rows), cols=width)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True
        tbl_pr = table._tbl.tblPr
        tbl_w = OxmlElement("w:tblW")
        tbl_w.set(qn("w:type"), "pct")
        tbl_w.set(qn("w:w"), "5000")
        tbl_pr.append(tbl_w)
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "autofit")
        tbl_pr.append(layout)
        size = 10 if width > 5 else 12
        for r, row in enumerate(rows):
            row_cells = table.rows[r].cells
            for c in range(width):
                text = row[c] if c < len(row) else ""
                cell_text(row_cells[c], text, size=size, bold=(r == 0), center=(r == 0))
            tr_pr = table.rows[r]._tr.get_or_add_trPr()
            cant = OxmlElement("w:cantSplit")
            tr_pr.append(cant)
            if r == 0:
                header = OxmlElement("w:tblHeader")
                tr_pr.append(header)
        paragraph(self.doc, "", indent=0, spacing=1.0, after=6)
        self.last_was_text = False

    def add_image(self, path: str, alt: str) -> None:
        from PIL import Image

        image_path = (ROOT / "docs" / path).resolve()
        if not image_path.exists():
            paragraph(self.doc, f"[нет файла {path}]")
            return
        with Image.open(image_path) as image:
            px_w, px_h = image.size
        max_w, max_h = 16.0, 21.0
        width = max_w
        height = width * px_h / px_w
        if height > max_h:
            height = max_h
            width = height * px_w / px_h
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run()
        run.add_picture(str(image_path), width=Cm(width))
        self.figure_no += 1
        caption = FIGURE_CAPTIONS.get(image_path.name, alt or "Иллюстрация")
        self.last_was_text = False
        paragraph(
            self.doc,
            f"Рисунок {self.figure_no} — {caption}",
            align=WD_ALIGN_PARAGRAPH.CENTER,
            indent=0,
            spacing=1.0,
            before=4,
            after=8,
            size=14,
        )

    def add_code(self, code: str) -> None:
        self.listing_no += 1
        paragraph(
            self.doc,
            f"Листинг {self.listing_no} — "
            f"{LISTING_CAPTIONS.get(self.listing_no, 'фрагмент')}",
            align=WD_ALIGN_PARAGRAPH.LEFT,
            indent=0,
            spacing=1.0,
            before=6,
            after=2,
            size=14,
            keep_next=True,
        )
        table = self.doc.add_table(rows=1, cols=1)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        cell = table.rows[0].cells[0]
        for extra in cell.paragraphs[1:]:
            extra._element.getparent().remove(extra._element)
        first = True
        for line in code.splitlines():
            p = cell.paragraphs[0] if first else cell.add_paragraph()
            first = False
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            pf = p.paragraph_format
            pf.first_line_indent = Cm(0)
            pf.line_spacing = 1.0
            pf.space_before = Pt(0)
            pf.space_after = Pt(0)
            run = p.add_run(line if line else " ")
            set_run(run, size=12, mono=True)
        paragraph(self.doc, "", indent=0, spacing=1.0, after=6)


# ======================================================================
def main() -> None:
    md_text = MD.read_text(encoding="utf-8")
    doc = docx.Document(str(TEMPLATE))
    fill_front_matter(doc)
    delete_instructions(doc)

    # титул и задание — без номера страницы
    for section_obj in doc.sections:
        section_obj.footer.is_linked_to_previous = False
        for footer_paragraph in list(section_obj.footer.paragraphs):
            for run in list(footer_paragraph.runs):
                run._element.getparent().remove(run._element)

    # вторая секция — сама записка, нумерация с 1
    section = doc.add_section(WD_SECTION.NEW_PAGE)
    section.footer.is_linked_to_previous = False
    footer_p = section.footer.paragraphs[0]
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    simple_field(footer_p, "PAGE")
    sect_pr = section._sectPr
    pg = OxmlElement("w:pgNumType")
    pg.set(qn("w:start"), "1")
    sect_pr.append(pg)
    for margin in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        pass

    # содержание: оформляем как обычный заголовок без стиля Heading,
    # чтобы раздел не попал в собственное оглавление
    toc_title = paragraph(
        doc,
        "СОДЕРЖАНИЕ",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        indent=0,
        spacing=1.5,
        before=0,
        after=12,
        size=14,
        bold=True,
        keep_next=True,
    )
    toc_p = doc.add_paragraph()
    toc_p.paragraph_format.first_line_indent = Cm(0)
    toc_p.paragraph_format.line_spacing = 1.5
    field(toc_p, r'TOC \o "1-2" \h \z \u',
          "Обновите поле (F9), чтобы построить содержание")

    builder = Builder(doc, md_text)
    builder.build()

    # обновление полей при открытии документа
    settings = doc.settings.element
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    settings.append(update)

    core = doc.core_properties
    core.title = THEME
    core.author = STUDENT
    core.subject = "РПЗ к курсовой работе"

    doc.save(str(OUT))
    print(f"Готово: {OUT}")
    print(f"таблиц: {builder.table_no}, рисунков: {builder.figure_no}, "
          f"листингов: {builder.listing_no}")


if __name__ == "__main__":
    main()
