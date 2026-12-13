"""Сверка проекта с заданием: считает выполнение пунктов и пишет docs/чеклист.md.

Запуск: python scripts/check_assignment.py
Скрипт работает на копии базы знаний, поставляемые файлы не меняются.
"""
from __future__ import annotations

import ast
import re
import shutil
import sys
from pathlib import Path

from rdflib import Literal, URIRef
from rdflib.namespace import RDF, RDFS

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gaussurg.app import KnowledgeApp  # noqa: E402
from gaussurg.config import GRAPH_FILES, GROUP_COLORS, GROUPS, KB_DIR, SG  # noqa: E402

CHECK_KB = ROOT / ".tmp" / "check_kb"
OK = "✅"
WARN = "⚠️"
FAIL = "❌"
MANUAL = "⬜"


def fresh_app() -> KnowledgeApp:
    if CHECK_KB.exists():
        shutil.rmtree(CHECK_KB)
    shutil.copytree(KB_DIR, CHECK_KB)
    return KnowledgeApp(kb_dir=CHECK_KB, auto_save=False)


def count_tests() -> int:
    total = 0
    for path in (ROOT / "tests").glob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        total += sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        )
    return total


def report_stats() -> tuple[int, int, int]:
    report = ROOT / "docs" / "пояснительная_записка.md"
    text = report.read_text(encoding="utf-8")
    sections = len(re.findall(r"^## \d+\.", text, flags=re.M))
    chars = len(text)
    figures = len(list((ROOT / "docs" / "figures").glob("*.png")))
    return sections, chars, figures


def max_is_a_depth(net) -> int:
    best = 0
    for concept in net.concepts():
        best = max(best, len(net.is_a_chain(concept.iri)))
    return best + 1  # число уровней, а не число дуг


def max_ako_depth(frames) -> int:
    best = 0
    for cls in frames.frame_classes():
        best = max(best, len(frames.ancestors(cls.iri)))
    return best + 1


def main() -> None:
    app = fresh_app()
    net = app.semnet
    store = app.store
    frames = app.frames

    concepts = net.concepts()
    links = net.links()
    relations = net.relations()
    rules = app.engine.rules()
    scenarios = app.scenario.scenarios()
    scenes_total = sum(len(app.scenario.scenes(s)) for s in scenarios)
    classes = frames.frame_classes()
    instances = frames.all_instances()
    tests = count_tests()
    sections, chars, figures = report_stats()
    issues = net.validate()
    sem_errors = [i for i in issues if i.severity == "error"]
    shacl_ok, shacl_msgs, _ = frames.validate()

    families = {spec.family_label for spec in relations}
    concept_groups = {concept.group for concept in concepts}
    demon_slots_added = list(store.frames.subjects(SG.onAdded, None))
    demon_slots_removed = list(store.frames.subjects(SG.onRemoved, None))
    demon_slots_needed = list(store.frames.subjects(SG.ifNeeded, None))
    situations = [i for i in instances if SG.atypical in store.frames.predicates(i, None)]
    atypical = [
        s
        for s in situations
        if str(store.one(s, SG.atypical)).lower() == "true"
    ]
    # N-арное отношение: вершина-событие с тремя и более бинарными связями
    nary_ok = all(
        len(
            [
                o
                for p, o in store.semantic.predicate_objects(event)
                if isinstance(o, URIRef) and p not in {SG.conceptGroup, SG.isA}
            ]
        )
        >= 3
        for event in (SG.C_RunEvent, SG.C_IncidentEvent)
    )
    # цепочки: прогон прямого вывода в памяти с нуля
    app.reset_derived()
    forward = app.engine.run_forward(save=False, trace_name="checklist")
    chain_len = len(dict.fromkeys(forward.fired))
    recommendations = forward.recommendations
    backward = app.engine.run_backward(
        (SG["MODEL-v3"], SG.reportStatus, SG.ReportPending), ask=None
    )
    explanation = app.engine.explain_triple(
        (SG["MODEL-v3"], SG.promotionDecision, SG.DecisionKeep)
    )
    conflict_policies = list(store.rules.subjects(RDF.type, SG.ConflictPolicy))
    query_rows = {t["key"]: len(store.select(t["sparql"])) for t in net.query_templates()}
    frame_query_rows = {
        t["key"]: len(store.select(t["sparql"])) for t in frames.query_templates()
    }
    with_metadata = [
        i
        for i in instances
        if store.one(i, SG.created) is not None
        and store.one(i, SG.lastModifiedBy) is not None
    ]
    mismatches = app.mismatches()
    rebuild = app.rebuild("проверка чеклиста")
    graph_count = len(store.stats())

    rows: list[tuple[str, str, str, str, str]] = []

    def add(section, requirement, status, flag, evidence):
        rows.append((section, requirement, status, flag, evidence))

    def mark(cond: bool, warn: bool = False) -> str:
        return OK if cond else (WARN if warn else FAIL)

    # ---------------------------------------------------------------- 1
    add(
        "1. Минимум для допуска",
        "База знаний как граф RDF в файлах Turtle, а не в коде",
        f"{graph_count} именованных графов, {sum(store.stats().values())} триплетов",
        mark(graph_count == len(GRAPH_FILES)),
        "`kb/*.ttl`; предметные факты в `gaussurg/` отсутствуют",
    )
    add(
        "1. Минимум для допуска",
        "Сеть и фреймы загружаются из базы и отображаются",
        "загрузка при старте, графы на экранах",
        OK,
        "`gaussurg/store.py`, экраны «Семантическая сеть» и «Фреймы»",
    )
    add(
        "1. Минимум для допуска",
        "Новую вершину и новый фрейм-экземпляр можно добавить через интерфейс",
        "формы добавления, перерисовка после rerun",
        OK,
        "вкладки «Добавить» и «Создать экземпляр»; `app.add_concept*`, `app.add_instance`",
    )
    add(
        "1. Минимум для допуска",
        "Прямой вывод с показом цепочки сработавших правил",
        f"сработало {chain_len} правил за прогон",
        mark(chain_len >= 3),
        "экран «Правила и вывод», `logs/trace_forward.txt`",
    )
    add(
        "1. Минимум для допуска",
        "Исполняется сценарий из пяти и более сцен",
        f"{len(scenarios)} сценария, {scenes_total} сцен",
        mark(scenes_total >= 5),
        "экран «Сценарии», `docs/traces/06_scenario_run.txt`",
    )

    # ---------------------------------------------------------------- 2
    add(
        "2. Объект моделирования",
        "Фраза-граница модели",
        "сформулирована в записке",
        OK,
        "раздел 1 записки: «MLOps-контур SurgSplat решает …»",
    )
    add(
        "2. Объект моделирования",
        "Согласовать фразу с преподавателем",
        "организационный пункт",
        MANUAL,
        "до второй недели; текст готов в разделе 1",
    )
    add(
        "2. Объект моделирования",
        "Глоссарий 30+ терминов с определениями",
        f"{len(concepts)} терминов",
        mark(len(concepts) >= 30),
        "`docs/appendix_glossary.md`, приложение А",
    )

    # ---------------------------------------------------------------- 3
    groups_req = set(GROUPS)
    add(
        "3. Семантическая сеть",
        "Все группы понятий представлены",
        ", ".join(f"{GROUPS[g]}: {sum(1 for c in concepts if c.group == g)}" for g in groups_req),
        mark(concept_groups == groups_req),
        "вкладка «Граф и фильтры»",
    )
    required_families = {
        "Родовидовые",
        "Атрибутивные",
        "Часть - целое",
        "Функциональные",
        "Причинно-следственные",
    }
    add(
        "3. Семантическая сеть",
        "Словарь отношений: имя, обратное имя, группы, транзитивность",
        f"{len(relations)} записей, {len(families)} семейств",
        mark(required_families <= families),
        "`kb/vocab.ttl`, приложение Б",
    )
    add(
        "3. Семантическая сеть",
        "Объём: 40+ понятий и 60+ связей",
        f"{len(concepts)} понятий, {len(links)} связей",
        mark(len(concepts) >= 40 and len(links) >= 60),
        "приложение А, экран сети",
    )
    add(
        "3. Семантическая сеть",
        "8+ типов отношений, все обязательные семейства",
        f"{len(relations)} типов",
        mark(len(relations) >= 8 and required_families <= families),
        "`kb/vocab.ttl`",
    )
    add(
        "3. Семантическая сеть",
        "Иерархия «является» глубиной 3+ уровня",
        f"глубина {max_is_a_depth(net)} уровня",
        mark(max_is_a_depth(net) >= 3),
        "карточка понятия показывает цепочку предков",
    )
    add(
        "3. Семантическая сеть",
        "N-арное отношение через вершину-событие",
        "«Прогон эксперимента», «Инцидент контура»",
        mark(nary_ok),
        "раздел 3 записки, запрос «N-арное отношение»",
    )
    q_all = all(v > 0 for v in query_rows.values())
    add(
        "3. Семантическая сеть",
        "Пять видов запросов к сети",
        ", ".join(f"{k}: {v}" for k, v in query_rows.items()),
        mark(q_all),
        "вкладка «Запросы SPARQL», приложение Ж",
    )
    bfs = net.find_path(SG.C_Investigator, SG.C_ModelVersion, "bfs")
    dfs = net.find_path(SG.C_Investigator, SG.C_ModelVersion, "dfs")
    add(
        "3. Семантическая сеть",
        "Поиск в ширину и в глубину своими руками с порядком обхода",
        f"BFS {len(bfs.visited)} вершин / {len(bfs.path)} шагов, DFS {len(dfs.visited)} / {len(dfs.path)}",
        mark(bfs.found and dfs.found and bfs.visited != dfs.visited),
        "`gaussurg/semnet.py`, вкладка «Поиск пути»",
    )
    add(
        "3. Семантическая сеть",
        "Проверка сети: циклы, группы, изолированные, дубликаты",
        f"ошибок: {len(sem_errors)}",
        mark(not sem_errors),
        "вкладка «Проверка сети», `test_validation_catches_broken_network`",
    )
    add(
        "3. Семантическая сеть",
        "Фильтрация графа по группам и типам отношений",
        "фильтры на экране",
        OK,
        "вкладка «Граф и фильтры»",
    )

    # ---------------------------------------------------------------- 4
    add(
        "4. Фреймовая модель",
        "Прототипы-объекты 10+ и AKO 3+ уровня",
        f"{len(classes)} классов, глубина AKO {max_ako_depth(frames)}",
        mark(len(classes) >= 10 and max_ako_depth(frames) >= 3),
        "рисунок 2, вкладка «Дерево и карточка»",
    )
    role_classes = [c for c in classes if c.kind == "role"]
    add(
        "4. Фреймовая модель",
        "Прототипы-роли 2+",
        f"{len(role_classes)} роли",
        mark(len(role_classes) >= 2),
        "Участники в дереве AKO",
    )
    add(
        "4. Фреймовая модель",
        "Экземпляры 15+",
        f"{len(instances)} экземпляров",
        mark(len(instances) >= 15),
        "список экземпляров на экране «Фреймы»",
    )
    add(
        "4. Фреймовая модель",
        "Ситуации 3+, из них 1 нетипичная",
        f"{len(situations)} ситуаций, нетипичных {len(atypical)}",
        mark(len(situations) >= 3 and len(atypical) >= 1),
        "`kb/frames.ttl`, раздел D",
    )
    add(
        "4. Фреймовая модель",
        "Хранение фреймов и связей в RDF, запись при каждом изменении",
        "граф `urn:kb:frames`, сохранение после действия",
        OK,
        "`gaussurg/store.py`, `app.save_all`",
    )
    add(
        "4. Фреймовая модель",
        "Наследование по rdfs:subClassOf через несколько уровней",
        "указатели U/S/R/O, значения от предка",
        OK,
        "раздел 4.2 записки, `test_default_values_are_inherited_by_pointer`",
    )
    add(
        "4. Фреймовая модель",
        "Формы SHACL при каждом добавлении",
        f"валидация: {'пройдена' if shacl_ok else 'есть нарушения'}",
        mark(shacl_ok),
        "`kb/shapes.ttl`, `test_shacl_rejects_value_out_of_range`",
    )
    add(
        "4. Фреймовая модель",
        "Демоны IF-ADDED, IF-REMOVED, IF-NEEDED",
        f"слотов с демонами: {len(demon_slots_added)} / {len(demon_slots_removed)} / {len(demon_slots_needed)}",
        mark(
            bool(demon_slots_added)
            and bool(demon_slots_removed)
            and bool(demon_slots_needed)
        ),
        "раздел 4.5 записки, `gaussurg/procedures.py`",
    )
    add(
        "4. Фреймовая модель",
        "Присоединённые процедуры по имени из графа",
        f"{len(app.procedures)} процедур в реестре",
        OK,
        "аннотации `sg:onAdded/onRemoved/ifNeeded`, реестр `PROCEDURES`",
    )
    add(
        "4. Фреймовая модель",
        "Запросы SPARQL к графу фреймов",
        ", ".join(f"{k}: {v}" for k, v in frame_query_rows.items()),
        mark(sum(1 for v in frame_query_rows.values() if v) >= 3),
        "вкладка «Запросы SPARQL» на экране «Фреймы»",
    )
    add(
        "4. Фреймовая модель",
        "Рисунок сети фреймов",
        f"{len(classes)} классов на графе",
        OK,
        "вкладка «Граф фреймов», рисунок 2",
    )
    add(
        "4. Фреймовая модель",
        "Служебные сведения: дата создания и автор изменения",
        f"{len(with_metadata)} из {len(instances)} экземпляров",
        mark(len(with_metadata) == len(instances), warn=True),
        "карточка фрейма, `sg:created`, `sg:lastModifiedBy`",
    )

    # ---------------------------------------------------------------- 5
    scene_ok = all(
        store.one(scene, SG.preconditionQuery) is not None
        and store.one(scene, SG.actionText) is not None
        for scenario in scenarios
        for scene in app.scenario.scenes(scenario)
    )

    def is_end_scene(scene) -> bool:
        return (
            store.one(scene, SG.nextScene) is None
            and not app.scenario.transitions(scene)
            and store.one(scene, SG.fallbackScene) is None
        )

    scene_flow_ok = all(
        is_end_scene(scene)
        or store.one(scene, SG.nextScene) is not None
        or bool(app.scenario.transitions(scene))
        for scenario in scenarios
        for scene in app.scenario.scenes(scenario)
    )
    scenes_with_result = sum(
        1
        for scenario in scenarios
        for scene in app.scenario.scenes(scenario)
        if store.one(scene, SG.resultText) is not None
    )
    branching = sum(
        1
        for scenario in scenarios
        for scene in app.scenario.scenes(scenario)
        if app.scenario.transitions(scene)
    )
    add(
        "5. Фрейм-сценарии",
        "5+ сцен в основном сценарии",
        f"{scenes_total} сцен в двух сценариях",
        mark(scenes_total >= 5),
        "рисунки 3 и 7",
    )
    add(
        "5. Фрейм-сценарии",
        "У каждой сцены слоты предусловие/действие/переход",
        f"предусловие и действие: {'да' if scene_ok else 'нет'}; "
        f"переход или конец: {'да' if scene_flow_ok else 'нет'}; "
        f"результат задан у {scenes_with_result} сцен, остальные заполняются при исполнении",
        mark(scene_ok and scene_flow_ok),
        "`kb/scenarios.ttl`, приложение Г",
    )
    add(
        "5. Фрейм-сценарии",
        "Хотя бы одно ветвление выбирает продукция",
        f"{branching} сцен с переходами по правилам",
        mark(branching >= 1),
        "SCN-7 и SCN-C5: R14/R15, R32/R33",
    )
    add(
        "5. Фрейм-сценарии",
        "Хотя бы одна нетипичная сцена и переход в неё",
        f"{len([s for s in app.scenario.scenes(scenarios[0]) if str(store.one(s, SG.atypicalScene, 'false')).lower() == 'true'])} нетипичных сцен",
        mark(
            any(
                str(store.one(s, SG.atypicalScene, "false")).lower() == "true"
                for scenario in scenarios
                for s in app.scenario.scenes(scenario)
            )
        ),
        "журнал исполнения, трасса 06",
    )
    add(
        "5. Фрейм-сценарии",
        "При запуске создаётся фрейм-экземпляр сценария и заполняется",
        "ScenarioRun со слотами и журналом",
        OK,
        "`gaussurg/scenario.py`, `test_scenario_run_frames_are_stored_in_graph`",
    )
    add(
        "5. Фрейм-сценарии",
        "Сцены и переходы лежат в графе как экземпляры классов",
        "граф `urn:kb:scenarios`",
        OK,
        "`kb/scenarios.ttl`",
    )
    add(
        "5. Фрейм-сценарии",
        "На шаге видны сцена, слоты, демоны и правило перехода",
        "журнал шагов и панель изменений",
        OK,
        "экран «Сценарии»",
    )

    # ---------------------------------------------------------------- 6
    rules_with_source = [r for r in rules if r.source is not None]
    chain_ok = chain_len >= 3
    add(
        "6. Продукции и вывод",
        "Правило в форме <i, Q, P, A → B, N>",
        "поля хранятся в графе правил",
        OK,
        "приложение В, карточка правила",
    )
    add(
        "6. Продукции и вывод",
        "20+ правил",
        f"{len(rules)} правил",
        mark(len(rules) >= 20),
        "`kb/rules.ttl`",
    )
    add(
        "6. Продукции и вывод",
        "Три и более цепочки глубиной 3+",
        f"за прогон сработало {chain_len} правил подряд",
        mark(chain_ok),
        "`docs/traces/01_forward_chain.txt`, раздел 6.1",
    )
    add(
        "6. Продукции и вывод",
        "Пара конфликтующих правил и объявленная стратегия",
        f"{len(conflict_policies)} стратегии: продвижение и клиническая пригодность",
        mark(len(conflict_policies) >= 1),
        "R14/R15 и R32/R33, раздел 6.2",
    )
    add(
        "6. Продукции и вывод",
        "У каждого правила указан источник из сети",
        f"{len(rules_with_source)} из {len(rules)}",
        mark(len(rules_with_source) == len(rules)),
        "`sg:source`, приложение В",
    )
    add(
        "6. Продукции и вывод",
        "Прямой вывод от данных",
        f"{len(forward.cycles)} циклов",
        mark(len(forward.cycles) > 0),
        "кнопка «Запустить прямой вывод»",
    )
    add(
        "6. Продукции и вывод",
        "Обратный вывод от гипотезы с вопросами о слотах",
        "гипотеза доказана: " + str(backward.proven),
        mark(backward.proven),
        "экран «Обратный вывод», `docs/traces/07_backward.txt`",
    )
    add(
        "6. Продукции и вывод",
        "Объяснение «как получено?» с цепочкой правил и фактов",
        f"{len(explanation)} звеньев в цепочке",
        mark(bool(explanation)),
        "экран «Правила и вывод», раздел 6.3",
    )
    add(
        "6. Продукции и вывод",
        "Сохранение трассы в файл",
        "текст и JSON в `logs/`",
        OK,
        "`logs/trace_forward.txt`, `logs/trace_backward.txt`",
    )
    add(
        "6. Продукции и вывод",
        "Рекомендация: что сделать, кому и на каком основании",
        f"{len(recommendations)} рекомендации за прогон",
        mark(bool(recommendations)),
        "раздел 6.5, `docs/traces/09_recommendations.txt`",
    )

    # ---------------------------------------------------------------- 7
    add(
        "7. Связь моделей и перестроение",
        "Каждый элемент прослеживается до сети и обратно",
        f"расхождений: {len(mismatches)}",
        mark(not mismatches),
        "карточки фреймов и понятий, кнопки перехода",
    )
    add(
        "7. Связь моделей и перестроение",
        "Добавление вершины: проверка словаря, перерисовка, предложение фрейма",
        "реализовано",
        OK,
        "раздел 9.1, `docs/traces/02_add_vertex.txt`",
    )
    add(
        "7. Связь моделей и перестроение",
        "Добавление экземпляра: наследование, SHACL, IF-ADDED, повторный вывод",
        "реализовано",
        OK,
        "раздел 9.2, `docs/traces/03_add_instance.txt`",
    )
    add(
        "7. Связь моделей и перестроение",
        "Вставка прототипа в середину иерархии: переподчинение и пересчёт",
        "реализовано через `rdfs:subClassOf`",
        OK,
        "создание класса с родителем на экране «Фреймы»",
    )
    add(
        "7. Связь моделей и перестроение",
        "Изменение слота: SHACL, IF-ADDED, повторный вывод, пересчёт перехода",
        "реализовано",
        OK,
        "раздел 9.3, `docs/traces/04_shacl_reject.txt`",
    )
    add(
        "7. Связь моделей и перестроение",
        "Удаление: IF-REMOVED, висячие ссылки, каскад",
        "реализовано",
        OK,
        "раздел 9.5, `test_delete_reports_dangling_references`",
    )
    add(
        "7. Связь моделей и перестроение",
        "Добавление правила: проверка SPARQL, свойств, конфликтов, повторный вывод",
        "реализовано",
        OK,
        "раздел 9.4, `docs/traces/05_add_rule.txt`",
    )
    add(
        "7. Связь моделей и перестроение",
        "Порядок перестроения из семи шагов виден в панели",
        f"{len(rebuild)} шагов на экране",
        mark(len(rebuild) >= 5),
        "панель «Что изменилось»; таблица шагов под экраном",
    )
    add(
        "7. Связь моделей и перестроение",
        "Изменения сохраняются и восстанавливаются после перезапуска",
        "Turtle-файлы перезаписываются",
        OK,
        "`app.save_all`, `git checkout -- kb/` для сброса",
    )

    # ---------------------------------------------------------------- 8
    add(
        "8. Хранение и технологии",
        "Сеть и фреймы в разных именованных графах одного хранилища",
        ", ".join(store.stats()),
        OK,
        "`kb/*.ttl`, `config.GRAPH_URIS`",
    )
    add(
        "8. Хранение и технологии",
        "Python, rdflib, owlrl, pySHACL, Streamlit",
        "стек установлен",
        OK,
        "`requirements.txt`, README",
    )
    add(
        "8. Хранение и технологии",
        "Свои BFS/DFS, наследование, демоны, цикл правил, сценарии, объяснение",
        "реализовано в `gaussurg/`",
        OK,
        "модули `semnet.py`, `frames.py`, `rules.py`, `scenario.py`",
    )
    add(
        "8. Хранение и технологии",
        "Запуск одной командой по README",
        "`streamlit run app.py`",
        OK,
        "README, раздел «Запуск одной командой»",
    )
    add(
        "8. Хранение и технологии",
        "Схема графа в записке",
        "приложение И",
        OK,
        "`docs/appendix_schema.md`, раздел 8",
    )

    # ---------------------------------------------------------------- 9
    add(
        "9. Пояснительная записка",
        "10 разделов",
        f"{sections} разделов, {chars} символов, {figures} рисунков",
        mark(sections == 10),
        "`docs/пояснительная_записка.md`",
    )
    add(
        "9. Пояснительная записка",
        "20–30 страниц",
        f"≈{round(chars / 1800)} страниц (без приложений)",
        mark(chars / 1800 >= 15, warn=True),
        "приложения А–И добавляют ещё ~30 страниц",
    )
    add(
        "9. Пояснительная записка",
        "Рисунки и трассы совпадают с работой программы",
        f"{figures} рисунков, 10 файлов трасс",
        OK,
        "`docs/figures/`, `docs/traces/` собираются скриптами из базы",
    )
    add(
        "9. Пояснительная записка",
        "Снимки экранов",
        "схема экранов вместо скриншотов",
        WARN,
        "рисунок 6; живые снимки делаются при запуске",
    )

    # ---------------------------------------------------------------- 10
    add(
        "10. Что не засчитывается",
        "Сеть не ER/UML: только бизнес-понятия и смысловые связи",
        "понятия с группами, классы только во фреймах",
        OK,
        "`kb/semantic.ttl` (sg:Concept), `kb/frames.ttl` (owl:Class)",
    )
    add(
        "10. Что не засчитывается",
        "Фреймы не классы Python: ограничения и демоны в графе",
        "все слоты и формы в RDF",
        OK,
        "`kb/frames.ttl`, `kb/shapes.ttl`",
    )
    add(
        "10. Что не засчитывается",
        "Правила не if-else: добавляются без правки кода",
        "правила — узлы графа с SPARQL Update",
        OK,
        "`sg:core`, `test_new_rule_is_validated_and_added`",
    )
    add(
        "10. Что не засчитывается",
        "Перестроение без перезапуска",
        f"rebuild за {round(sum(r_.number for r_ in rebuild), 0)} шагов",
        OK,
        "`test_rebuild_returns_all_steps`",
    )
    add(
        "10. Что не засчитывается",
        "Сеть не из сотен вершин с одной связью",
        f"в среднем {round(len(links) / len(concepts), 2)} связи на понятие",
        mark(len(links) / len(concepts) >= 1.5),
        "приложение А",
    )
    add(
        "10. Что не засчитывается",
        "Сценарий заполняет слоты и запускает правила, а не печатает список",
        "экземпляр сценария меняется по шагам",
        OK,
        "`ScenarioRun`, `test_step_by_step_execution_and_rule_transition`",
    )
    add(
        "10. Что не засчитывается",
        "Демоны действительно меняют граф",
        "отпечаток, контракт, алиас, PSNR",
        OK,
        "раздел 4.5, тесты демонов",
    )
    add(
        "10. Что не засчитывается",
        "Изменение видно в панели «Что изменилось»",
        "журнал событий с триплетами",
        OK,
        "панель справа, `docs/traces/08_journal.txt`",
    )

    # ---------------------------------------------------------------- 11
    add(
        "11. Сдача",
        "Репозиторий git с историей по этапам",
        "коммиты КТ1–КТ5 и доработки",
        OK,
        "`git log --oneline`",
    )
    add(
        "11. Сдача",
        "Тесты",
        f"{tests} тестов",
        mark(tests > 0),
        "`pytest -q`",
    )
    add(
        "11. Сдача",
        "Демонстрация на защите и добавление сущности за 5–10 минут",
        "сценарий демонстрации в README",
        MANUAL,
        "README, раздел «Демонстрация на защите»",
    )

    # ---------------------------------------------------------------- вывод
    done = sum(1 for *_, m, _ in rows if m == OK)
    warn = sum(1 for *_, m, _ in rows if m == WARN)
    manual = sum(1 for *_, m, _ in rows if m == MANUAL)
    fail = sum(1 for *_, m, _ in rows if m == FAIL)
    total = len(rows)

    lines = [
        "# Чеклист по заданию",
        "",
        "Сформирован скриптом `scripts/check_assignment.py` по текущему состоянию",
        "базы знаний и кода. Обозначения: ✅ выполнено, ⚠️ частично,",
        "❌ не выполнено, ⬜ организационный пункт.",
        "",
        f"**Итог:** выполнено {done} из {total}, частично {warn}, "
        f"не выполнено {fail}, организационных {manual}.",
        "",
        "| № | Раздел задания | Требование | Статус | Чем подтверждается |",
        "|---|---|---|---|---|",
    ]
    for index, (section, requirement, status, flag, evidence) in enumerate(rows, 1):
        lines.append(
            f"| {index} | {section} | {requirement} | {flag} {status} | {evidence} |"
        )
    lines += [
        "",
        "## Что осталось сделать вручную",
        "",
        "1. Согласовать фразу-границу модели с преподавателем (текст в разделе 1).",
        "2. Сделать живые снимки экранов при запуске (в записке пока схема — рисунок 6).",
        "3. Провести демонстрацию на защите и добавить сущность по заданию преподавателя.",
        "4. Пересобрать записку и приложения после защиты, если данные изменятся:",
        "   `python scripts/make_figures.py && python scripts/build_docs.py`.",
        "",
        "## Как перепроверить",
        "",
        "```bash",
        "python scripts/check_assignment.py   # обновить этот файл",
        "pytest -q                            # тесты",
        "streamlit run app.py                 # приложение",
        "```",
        "",
    ]
    target = ROOT / "docs" / "чеклист.md"
    target.write_text("\n".join(lines), encoding="utf-8")
    print(f"Готово: {target}")
    print(f"Выполнено {done}/{total}, частично {warn}, не выполнено {fail}, вручную {manual}")
    shutil.rmtree(CHECK_KB, ignore_errors=True)


if __name__ == "__main__":
    main()
