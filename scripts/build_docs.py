"""Генерация приложений к пояснительной записке из базы знаний.

Все таблицы собираются из графа, поэтому отчёт не расходится с базой.
Запуск: python scripts/build_docs.py  → docs/appendix_*.md
"""
from __future__ import annotations

import sys
from pathlib import Path

from rdflib import Literal, URIRef

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gaussurg.app import KnowledgeApp  # noqa: E402
from gaussurg.config import GROUPS, SG  # noqa: E402

DOCS = ROOT / "docs"


def write(name: str, lines: list[str]) -> Path:
    path = DOCS / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  {path.name} ({len(lines)} строк)")
    return path


def glossary(app: KnowledgeApp) -> None:
    lines = [
        "# Приложение А. Глоссарий предметной области",
        "",
        "Термины выписаны из семантической сети: это же множество понятий используется",
        "как вершины сети и как имена фреймов.",
        "",
        "| № | Термин | Группа | Определение |",
        "|---|---|---|---|",
    ]
    for index, concept in enumerate(app.semnet.concepts(), start=1):
        lines.append(
            f"| {index} | {concept.label} | {GROUPS.get(concept.group, concept.group)} "
            f"| {concept.definition or '—'} |"
        )
    write("appendix_glossary.md", lines)


def vocabulary(app: KnowledgeApp) -> None:
    lines = [
        "# Приложение Б. Словарь отношений",
        "",
        "Каждая новая связь проверяется по этому словарю: имя, обратное имя, группы",
        "понятий на входе и выходе, транзитивность, семейство.",
        "",
        "| Отношение | Обратное имя | Семейство | Область определения | Область значений | Транзитивно |",
        "|---|---|---|---|---|---|",
    ]
    for spec in app.semnet.relations():
        domain = ", ".join(GROUPS.get(g, g) for g in spec.domain_groups) or "любая"
        range_ = (
            "литерал"
            if spec.range_kind == "literal"
            else (", ".join(GROUPS.get(g, g) for g in spec.range_groups) or "любая")
        )
        lines.append(
            f"| {spec.label} | {spec.inverse_name} | {spec.family_label} | {domain} "
            f"| {range_} | {'да' if spec.transitive else 'нет'} |"
        )
    write("appendix_vocab.md", lines)


def rules(app: KnowledgeApp) -> None:
    lines = [
        "# Приложение В. База продукций в форме <i, Q, P, A → B, N>",
        "",
        "| i | Q — сфера | P — условие применимости | A → B | N — постусловие | Приоритет | Источник |",
        "|---|---|---|---|---|---|---|",
    ]
    for rule in sorted(app.engine.rules(only_active=False), key=lambda r: r.rule_id):
        scope = app.store.label(rule.scope) if rule.scope else "—"
        source = app.store.label(rule.source) if rule.source else "—"
        text = rule.rule_text.replace("|", "\\|")
        lines.append(
            f"| {rule.rule_id} | {scope} | {rule.precondition} | {text} "
            f"| {rule.post_action} | {rule.priority} | {source} |"
        )
    lines += ["", "## Стратегии разрешения конфликтов", ""]
    for policy in app.store.rules.subjects(
        URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), SG.ConflictPolicy
    ):
        lines.append(
            f"- **{app.store.label(policy)}**: стратегия "
            f"«{app.store.one(policy, SG.strategy)}», группа "
            f"{app.store.label(app.store.one(policy, SG.conflictGroup))}"
        )
    write("appendix_rules.md", lines)


def scenes(app: KnowledgeApp) -> None:
    scenario = app.scenario.scenarios()[0]
    lines = [
        "# Приложение Г. Сцены фрейм-сценария",
        "",
        f"Сценарий: «{app.store.label(scenario)}».",
        "",
        "| № | Сцена | Предусловие (SPARQL ASK) | Действие | Переход | Вопрос пользователю |",
        "|---|---|---|---|---|---|",
    ]
    for scene in app.scenario.scenes(scenario):
        number = app.store.one(scene, SG.sceneNumber, "—")
        precondition = str(app.store.one(scene, SG.preconditionQuery, ""))
        precondition = precondition.replace("\n", " ").replace("|", "\\|")
        action = str(app.store.one(scene, SG.actionText, "")).replace("|", "\\|")
        transitions = app.scenario.transitions(scene)
        if transitions:
            transition = "; ".join(
                f"по {t['rule_id']} → {app.store.label(t['target'])}" for t in transitions
            )
        else:
            plain = app.store.one(scene, SG.nextScene)
            transition = f"далее → {app.store.label(plain)}" if plain else "завершение"
        question = str(app.store.one(scene, SG.dialogQuestion, "")).replace("|", "\\|")
        atypical = str(app.store.one(scene, SG.atypicalScene, "false")).lower() == "true"
        lines.append(
            f"| {number}{' (нетипичная)' if atypical else ''} | {app.store.label(scene)} "
            f"| `{precondition}` | {action} | {transition} | {question or '—'} |"
        )
    write("appendix_scenes.md", lines)


def frames(app: KnowledgeApp) -> None:
    lines = [
        "# Приложение Д. Карточки фреймов в форме методички",
        "",
    ]
    order = [
        SG.PrepareStage,
        SG.TrainStage,
        SG.EvaluateStage,
        SG.RegisterStage,
        SG.Video if False else SG.Artifact,
        SG.ModelVersion,
    ]
    seen = set()
    for cls in order:
        if cls in seen:
            continue
        seen.add(cls)
        lines += [f"## {app.store.label(cls)}", ""]
        lines.append("| Слот | Значение | Тип | Насл. | Способ получения | Демон |")
        lines.append("|---|---|---|---|---|---|")
        for row in app.frames.frame_card(cls):
            lines.append(
                f"| {row.slot} | {row.value} | {row.type_label} | {row.pointer} "
                f"| {row.acquisition} | {row.demon} |"
            )
        lines.append("")
    write("appendix_frames.md", lines)


def paths(app: KnowledgeApp) -> None:
    pairs = [
        (SG.C_Investigator, SG.C_ModelVersion),
        (SG.C_Clip, SG.C_ChampionAlias),
        (SG.C_Supervisor, SG.C_ConfigFingerprint),
    ]
    lines = [
        "# Приложение Е. Сравнение поиска в глубину и в ширину",
        "",
        "| Пара понятий | Метод | Вершин обойдено | Длина пути | Путь |",
        "|---|---|---|---|---|",
    ]
    for start, goal in pairs:
        for method in ("bfs", "dfs"):
            result = app.semnet.find_path(start, goal, method)
            lines.append(
                f"| {app.store.label(start)} → {app.store.label(goal)} "
                f"| {'в ширину' if method == 'bfs' else 'в глубину'} "
                f"| {len(result.visited)} | {len(result.path) if result.found else '—'} "
                f"| {' → '.join(result.path) if result.found else 'не найден'} |"
            )
    write("appendix_paths.md", lines)


def queries(app: KnowledgeApp) -> None:
    lines = [
        "# Приложение Ж. Результаты запросов к сети и фреймам",
        "",
        "## Запросы к семантической сети",
    ]
    for template in app.semnet.query_templates():
        rows = app.store.select(template["sparql"])
        lines += ["", f"### {template['title']}", "", template["question"], "", "```sparql",
                  template["sparql"].strip(), "```", "",
                  f"Подстановок: {len(rows)}", ""]
        if rows:
            headers = list(rows[0])
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("|" + "---|" * len(headers))
            for row in rows[:12]:
                lines.append(
                    "| " + " | ".join(app.store.label(value) if value else "—" for value in row.values()) + " |"
                )
    lines += ["", "## Запросы к фреймовой модели"]
    for template in app.frames.query_templates():
        rows = app.store.select(template["sparql"])
        lines += ["", f"### {template['title']}", "", "```sparql",
                  template["sparql"].strip(), "```", "", f"Подстановок: {len(rows)}", ""]
        if rows:
            headers = list(rows[0])
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("|" + "---|" * len(headers))
            for row in rows[:12]:
                lines.append(
                    "| " + " | ".join(app.store.label(value) if value else "—" for value in row.values()) + " |"
                )
    write("appendix_queries.md", lines)


def graph_schema(app: KnowledgeApp) -> None:
    lines = [
        "# Приложение И. Схема графа знаний",
        "",
        "| Именованный граф | Файл | Триплетов | Что лежит |",
        "|---|---|---|---|",
    ]
    purpose = {
        "vocab": "словарь отношений: имя, обратное имя, группы, транзитивность",
        "semantic": "семантическая сеть: понятия, группы, связи",
        "frames": "фреймовая модель: классы, слоты, демоны, экземпляры, ситуации",
        "rules": "продукции, стратегии разрешения конфликтов",
        "scenarios": "сценарии, сцены, переходы",
        "shapes": "формы SHACL: типы, диапазоны, обязательность",
    }
    stats = app.store.stats()
    for name, size in stats.items():
        lines.append(
            f"| urn:kb:{name} | kb/{name}.ttl | {size} | {purpose.get(name, '')} |"
        )
    lines += [
        "",
        "## Свойства фреймовой модели",
        "",
        "| Свойство | Тип | Домен | Диапазон | Указатель | Демон |",
        "|---|---|---|---|---|---|",
    ]
    for cls in app.frames.frame_classes():
        for slot in app.frames.slots_of(cls.iri):
            if slot.owner != cls.iri:
                continue
            demons = ", ".join(d for d in slot.demons if d) or "—"
            lines.append(
                f"| {slot.label} | {slot.kind} | {app.store.label(slot.owner)} "
                f"| {slot.range_label} | {slot.pointer} | {demons} |"
            )
    lines += [
        "",
        "Семантическая сеть и фреймовая модель связаны явными ссылками",
        "`sg:frame` / `sg:semanticConcept`; правила ссылаются на сцены свойством",
        "`sg:scope`, а на вершину группы «бизнес-правила» — свойством `sg:source`.",
    ]
    write("appendix_schema.md", lines)


def main() -> None:
    app = KnowledgeApp(auto_save=False)
    # вывод пересчитывается в памяти, чтобы таблицы приложений показывали
    # те же заключения, что видит пользователь на экране «Правила и вывод»
    app.engine.run_forward(save=False, trace_name="appendix")
    print("Приложения:")
    glossary(app)
    vocabulary(app)
    rules(app)
    scenes(app)
    frames(app)
    paths(app)
    queries(app)
    graph_schema(app)


if __name__ == "__main__":
    main()
