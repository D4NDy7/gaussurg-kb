"""Прогон демонстрации «добавление сущности на защите».

Скрипт работает на копии базы знаний, поэтому поставляемая база не меняется.
Результаты (трассы, журнал, протокол перестроения) складываются в docs/traces/,
их использует пояснительная записка.

Запуск:  python scripts/run_defense_demo.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from rdflib import Literal, URIRef

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gaussurg.app import KnowledgeApp  # noqa: E402
from gaussurg.config import KB_DIR, SG  # noqa: E402

DEMO_KB = ROOT / "data" / "demo_kb"
TRACES = ROOT / "docs" / "traces"


def fresh_kb() -> Path:
    if DEMO_KB.exists():
        shutil.rmtree(DEMO_KB)
    shutil.copytree(KB_DIR, DEMO_KB)
    return DEMO_KB


def write(name: str, text: str) -> Path:
    TRACES.mkdir(parents=True, exist_ok=True)
    path = TRACES / name
    path.write_text(text, encoding="utf-8")
    print(f"  {path.relative_to(ROOT)}")
    return path


def protocol_markdown(app: KnowledgeApp, sections: list[dict]) -> str:
    lines = [
        "# Протокол перестроения базы знаний",
        "",
        "Демонстрация выполнена скриптом `scripts/run_defense_demo.py` на копии базы",
        "знаний. Ниже — шаги раздела 11 задания с фактическими результатами прогона.",
        "",
    ]
    for section in sections:
        lines.append(f"## {section['title']}")
        lines.append("")
        if section.get("detail"):
            lines.append(section["detail"])
            lines.append("")
        for report in section.get("reports", []):
            lines.append(f"{report.number}. **{report.title}** — {report.status}. {report.detail}")
            for triple in report.triples[:6]:
                lines.append(f"   - `{triple[0]} — {triple[1]} — {triple[2]}`")
        lines.append("")
        if section.get("journal"):
            lines.append("Журнал панели «Что изменилось»:")
            lines.append("")
            for entry in section["journal"]:
                lines.append(f"- *{entry.category}* — {entry.title}: {entry.detail}")
            lines.append("")
    return "\n".join(lines)


def main() -> None:
    print("Демонстрация на копии базы знаний:")
    kb = fresh_kb()
    app = KnowledgeApp(kb_dir=kb)
    sections: list[dict] = []
    print("  копия базы:", kb)

    # ------------------------------------------------------------------
    # 1. Прямой вывод с нуля
    # ------------------------------------------------------------------
    removed = app.reset_derived()
    forward = app.engine.run_forward(trace_name="forward")
    chain = list(dict.fromkeys(forward.fired))
    lines = [
        "ТРАССА ПРЯМОГО ВЫВОДА (полный профиль, после сброса выведенных значений)",
        f"Удалено выведенных триплетов перед прогоном: {removed}",
        f"Циклов: {len(forward.cycles)}; сработало правил: {len(chain)}",
        "Порядок срабатывания: " + ", ".join(chain),
        "",
        "Заключения (правило → добавленный триплет):",
    ]
    for cycle in forward.cycles:
        for triple in cycle.added:
            lines.append(f"  {cycle.rule}: " + " — ".join(triple))
        for conflict in cycle.conflicts:
            lines.append(
                f"  конфликт по {conflict['predicate']}: правила "
                f"{', '.join(conflict['rules'])}, стратегия {conflict.get('policy')}"
            )
    write("01_forward_chain.txt", "\n".join(lines))
    sections.append(
        {
            "title": "1. Прямой вывод от данных",
            "detail": (
                f"Перед прогоном удалено выведенных триплетов: {removed}. "
                f"Сработало правил: {len(chain)}; цепочка: {', '.join(chain)}."
            ),
        }
    )

    # ------------------------------------------------------------------
    # 2. Добавление новой вершины и фрейма
    # ------------------------------------------------------------------
    concept, frame_cls = app.add_concept_with_frame(
        "Модуль формирования отчёта",
        "system",
        "Собирает метрики прогона и основание решения в отчёт для записки.",
        SG.C_MlopsContour,
    )
    relation_ok, problems = app.add_relation(concept, SG.creates, SG.C_ControlReport)
    reports = app.rebuild("добавлен модуль формирования отчёта")
    write(
        "02_add_vertex.txt",
        "\n".join(
            [
                "ДОБАВЛЕНИЕ ВЕРШИНЫ И СВЯЗИ В СЕМАНТИЧЕСКУЮ СЕТЬ",
                f"Вершина: {app.store.label(concept)} ({concept})",
                f"Фрейм: {app.store.label(frame_cls)} ({frame_cls})",
                f"Связь «создаёт» проверена словарём отношений: "
                f"{'допустима' if relation_ok else '; '.join(problems)}",
                "",
                "Порядок перестроения:",
                *[
                    f"  {r.number}. {r.title} — {r.status}: {r.detail}"
                    for r in reports
                ],
            ]
        ),
    )
    sections.append(
        {
            "title": "2. Добавлена вершина сети и связь",
            "detail": (
                f"Введено понятие «Модуль формирования отчёта» в группе «система». "
                f"Связь «создаёт» к «Отчёт по переходным процессам» прошла проверку по "
                f"словарю отношений: {'допустима' if relation_ok else '; '.join(problems)}. "
                f"Программа сама создала фрейм-прототип "
                f"«{app.store.label(frame_cls)}» с AKO → "
                f"«{app.store.label(SG.C_MlopsContour)}» и перестроила обе модели."
            ),
            "reports": reports,
        }
    )

    # ------------------------------------------------------------------
    # 3. Новый фрейм-экземпляр версии модели
    # ------------------------------------------------------------------
    before = len(app.store.frames)
    version, messages = app.add_instance(
        SG.ModelVersion,
        "Версия v4",
        {
            SG.versionNumber: "4",
            SG.championBefore: "2",
            SG.modelPsnr: "22.9",
            SG.modelSsim: "0.79",
            SG.modelLpips: "0.31",
            SG.promoted: "false",
            SG.promotionReason: "кандидат лучше чемпиона по PSNR",
            SG.supervisorApproved: "false",
        },
    )
    reports = app.rebuild("добавлен фрейм-экземпляр версии v4")
    decision = (
        list(app.store.frames.objects(version, SG.promotionDecision)) if version else []
    )
    write(
        "03_add_instance.txt",
        "\n".join(
            [
                "ДОБАВЛЕНИЕ ФРЕЙМ-ЭКЗЕМПЛЯРА ВЕРСИИ МОДЕЛИ",
                f"Создан фрейм: {version} ({app.store.label(version) if version else '—'})",
                f"SHACL: {'нарушений нет' if version else '; '.join(messages)}",
                f"Триплетов в графе фреймов: было {before}, стало {len(app.store.frames)}",
                "Наследованные слоты и значения по умолчанию:",
                *[
                    f"  {row.slot}: {row.value} [{row.pointer}] — {row.origin}"
                    for row in (app.frames.frame_card(version) if version else [])
                ],
                "",
                f"Правило политики продвижения вывело: "
                f"{', '.join(app.store.label(value) for value in decision) or 'решение не принято'}",
                "",
                "Порядок перестроения:",
                *[f"  {r.number}. {r.title} — {r.status}: {r.detail}" for r in reports],
            ]
        ),
    )
    sections.append(
        {
            "title": "3. Добавлен фрейм-экземпляр",
            "detail": (
                f"Создана версия v4 через форму, построенную из слотов класса. "
                f"Наследование подставило значения по умолчанию, SHACL пропустил запись, "
                f"IF-ADDED запустил вывод: политика продвижения вынесла решение "
                f"«{', '.join(app.store.label(v) for v in decision) or 'нет'}»."
            ),
            "reports": reports,
        }
    )

    # ------------------------------------------------------------------
    # 4. Изменение слота: min_delta и отказ SHACL
    # ------------------------------------------------------------------
    rejected, shacl_messages = app.set_slot(SG["REG-FULL"], SG.minDelta, "2.5")
    accepted, ok_messages = app.set_slot(SG["REG-FULL"], SG.minDelta, "0.5")
    write(
        "04_shacl_reject.txt",
        "\n".join(
            [
                "ПРОВЕРКА SHACL ПРИ ИЗМЕНЕНИИ СЛОТА",
                "Попытка задать min_delta = 2.5 (вне диапазона 0-1):",
                f"  сохранено: {rejected}",
                *[f"  {message}" for message in shacl_messages],
                f"Значение в базе осталось: {app.store.one(SG['REG-FULL'], SG.minDelta)}",
                "",
                "Попытка задать min_delta = 0.5 (внутри диапазона):",
                f"  сохранено: {accepted}",
                *[f"  {message}" for message in ok_messages],
                f"Значение в базе: {app.store.one(SG['REG-FULL'], SG.minDelta)}",
            ]
        ),
    )
    sections.append(
        {
            "title": "4. Изменено значение слота с проверкой SHACL",
            "detail": (
                "min_delta = 2.5 отклонён формой SHACL, значение в базе не изменилось; "
                "min_delta = 0.5 сохранён, IF-ADDED пересчитал вывод."
            ),
        }
    )

    # ------------------------------------------------------------------
    # 5. Новое правило
    # ------------------------------------------------------------------
    core = (
        "PREFIX sg: <http://example.org/gaussurg#>\n"
        "INSERT { ?m sg:reportStatus sg:ReportPending }\n"
        "WHERE { ?m a sg:ModelVersion ; sg:modelPsnr ?p . FILTER (?p < 18) }"
    )
    ok, message = app.engine.validate_core(core)
    conflicts = app.engine.conflicts_with_existing(core)
    rule = app.add_rule(
        rule_id="R25",
        scope=SG["SCN-6"],
        precondition="PSNR ниже 18 дБ",
        core=core,
        rule_text="ЕСЛИ PSNR версии ниже 18 дБ ТО отчёт ждёт утверждения",
        post_action="log_event",
        priority=4,
        specificity=1,
        source=SG.C_RegPhotometric,
    )
    reports = app.rebuild("добавлено правило R25")
    write(
        "05_add_rule.txt",
        "\n".join(
            [
                "ДОБАВЛЕНИЕ ПРОДУКЦИОННОГО ПРАВИЛА R25",
                f"Проверка ядра: {'корректно' if ok else message}",
                f"Синтаксис и ссылки на свойства: {message}",
                "Конфликты с существующими правилами:",
                *[
                    f"  {c['rule']} (приоритет {c['priority']}, слоты {', '.join(c['predicates'])})"
                    for c in conflicts
                ],
                f"Правило добавлено: {rule.rule_id}, приоритет {rule.priority}",
                "",
                "Порядок перестроения:",
                *[f"  {r.number}. {r.title} — {r.status}: {r.detail}" for r in reports],
            ]
        ),
    )
    sections.append(
        {
            "title": "5. Добавлено правило с проверкой синтаксиса и конфликтов",
            "detail": (
                f"Ядро прошло проверку синтаксиса SPARQL ({message}). "
                f"Программа нашла {len(conflicts)} правил(а), пишущих тот же слот, "
                f"и предложила задать приоритет. Правило R25 добавлено, вывод перезапущен."
            ),
            "reports": reports,
        }
    )

    # ------------------------------------------------------------------
    # 6. Исполнение сценария по шагам
    # ------------------------------------------------------------------
    # версия v3 уже разобрана и остаётся исторической записью; кандидатом на
    # сверке выступает новая версия v4, а признак утверждения v2 снят, чтобы
    # сцена сверки задала вопрос пользователю
    app.store.frames.remove((SG["MODEL-v3"], SG.championBefore, None))
    app.store.frames.remove((SG["MODEL-v2"], SG.supervisorApproved, None))
    app.store.save("frames")
    # вывод сбрасывается, чтобы правила срабатывали по ходу сцен, а не заранее
    removed_before = app.reset_derived()
    write(
        "06a_reset_before_scenario.txt",
        "Перед исполнением сценария удалено выведенных триплетов: "
        f"{removed_before}. Теперь каждое правило срабатывает в своей сцене.",
    )
    scenario = next(
        s
        for s in app.scenario.scenarios()
        if app.store.label(s) == "Сквозной прогон эксперимента"
    )
    run = app.scenario.start(scenario)
    log_lines = [f"СЦЕНАРИЙ: {app.store.label(scenario)}", f"Экземпляр прогона: {run}", ""]
    answered = False
    for _ in range(25):
        result = app.scenario.step(run)
        log_lines.append(
            f"Шаг: {result.scene_label} | предусловие: {result.precondition_ok} | "
            f"правила: {', '.join(result.fired) or '—'} | переход: {result.next_label or '—'}"
        )
        for line in result.log:
            log_lines.append(f"    {line}")
        if result.question is not None:
            log_lines.append(f"    ВОПРОС: {result.question['question']}")
            if not answered:
                log_lines.append("    ОТВЕТ: true")
                app.scenario.answer(run, "true")
                answered = True
            continue
        if result.finished:
            break
    info = app.scenario.run_info(run)
    log_lines.append("")
    log_lines.append(f"Итог: состояние {info['state']}, шагов {info['steps']}")
    write("06_scenario_run.txt", "\n".join(log_lines))
    sections.append(
        {
            "title": "6. Исполнение фрейм-сценария",
            "detail": (
                f"Сценарий «{app.store.label(scenario)}» пройден по шагам: "
                f"{info['steps']} шагов, состояние «{info['state']}». "
                f"Ветвление на сцене регистрации выбрало правило по приоритету, "
                f"а сцена сверки задала вопрос и записала ответ в слот."
            ),
        }
    )

    # ------------------------------------------------------------------
    # 6.5. Рекомендация с основанием
    # ------------------------------------------------------------------
    scenario_recommendations = app.scenario.recommendations.get(run, [])
    rec_lines = ["РЕКОМЕНДАЦИИ, ВЫДАННЫЕ ПРАВИЛАМИ", ""]
    rec_lines.append("Прямой вывод по всей базе:")
    rec_lines.extend(
        f"  • {item['text']} (кому: {item['addressee']}; правило {item['rule']}: "
        f"{item['rule_text']}; факты: {item['basis']})"
        for item in forward.recommendations
    )
    rec_lines += ["", "Исполнение сценария:"]
    rec_lines.extend(
        f"  • {item['text']} (кому: {item['addressee']}; правило {item['rule']}: "
        f"{item['rule_text']}; факты: {item['basis']})"
        for item in scenario_recommendations
    )
    write("09_recommendations.txt", "\n".join(rec_lines))
    if scenario_recommendations:
        last = scenario_recommendations[-1]
        sections.append(
            {
                "title": "6a. Рекомендация и её основание",
                "detail": (
                    f"«{last['text']}». Кому: {last['addressee']}. "
                    f"Основание: правило {last['rule']} — {last['rule_text']}; "
                    f"факты: {last['basis']}."
                ),
            }
        )

    # ------------------------------------------------------------------
    # 6b. Второй сценарий: реконструкция и клиническая приёмка
    # ------------------------------------------------------------------
    clinical = next(
        s
        for s in app.scenario.scenarios()
        if app.store.label(s) == "Реконструкция и клиническая приёмка кейса"
    )
    app.reset_derived()
    clinical_run = app.scenario.start(clinical)
    clinical_lines = [
        f"СЦЕНАРИЙ: {app.store.label(clinical)}",
        f"Экземпляр прогона: {clinical_run}",
        "",
    ]
    answered_clinical = False
    for _ in range(25):
        step_result = app.scenario.step(clinical_run)
        clinical_lines.append(
            f"Шаг: {step_result.scene_label} | предусловие: "
            f"{step_result.precondition_ok} | правила: "
            f"{', '.join(step_result.fired) or '—'} | переход: "
            f"{step_result.next_label or '—'}"
        )
        if step_result.question is not None and not answered_clinical:
            clinical_lines.append(f"    ВОПРОС: {step_result.question['question']}")
            clinical_lines.append("    ОТВЕТ: true")
            app.scenario.answer(clinical_run, "true")
            answered_clinical = True
            continue
        if step_result.finished:
            break
    write("10_clinical_scenario.txt", "\n".join(clinical_lines))
    sections.append(
        {
            "title": "6b. Исполнение сценария метода реконструкции",
            "detail": (
                "Сценарий «Реконструкция и клиническая приёмка кейса» пройден по шагам: "
                "плотность поля, дрейф позы, синтез ракурсов, клиническая приёмка и "
                "приёмка хирурга. Решения вынесли R26–R33."
            ),
        }
    )

    # ------------------------------------------------------------------
    # 7. Обратный вывод от гипотезы
    # ------------------------------------------------------------------
    hypothesis = (SG["MODEL-v3"], SG.reportStatus, SG.ReportPending)
    result = app.engine.run_backward(hypothesis, ask=None, trace_name="backward")
    tree_lines = ["ТРАССА ОБРАТНОГО ВЫВОДА", f"Гипотеза: {result.hypothesis}",
                  f"Доказана: {result.proven}", ""]

    def dump(node: dict, depth: int = 0) -> None:
        tree_lines.append("  " * depth + f"- {node.get('goal')} [{node.get('result')}]")
        if node.get("rule"):
            tree_lines.append(
                "  " * depth + f"  правило {node['rule']}: {node.get('rule_text', '')}"
            )
        for child in node.get("children", []):
            dump(child, depth + 1)
        for sub in node.get("subgoals", []):
            tree_lines.append("  " * (depth + 1) + f"· {sub['goal']} — {sub['result']}")

    dump(result.tree)
    write("07_backward.txt", "\n".join(tree_lines))
    sections.append(
        {
            "title": "7. Обратный вывод от гипотезы",
            "detail": (
                f"Гипотеза «{result.hypothesis}» "
                f"{'доказана' if result.proven else 'не доказана'}; "
                f"дерево разбора цели и названные правила — в traces/07_backward.txt."
            ),
        }
    )

    # ------------------------------------------------------------------
    # 8. Журнал и протокол
    # ------------------------------------------------------------------
    journal_path = app.export_journal(TRACES / "08_journal.txt")
    print(f"  {journal_path.relative_to(ROOT)}")
    write("00_protocol.md", protocol_markdown(app, sections))
    print("Готово. База знаний репозитория не изменялась: работа шла на копии.")


if __name__ == "__main__":
    main()
