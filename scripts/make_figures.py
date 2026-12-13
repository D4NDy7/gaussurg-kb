"""Построение рисунков для пояснительной записки из базы знаний.

Раскладка задана вручную, чтобы рисунки читались на странице А4:
сеть — цепочка стадий с артефактами и ролями, дерево AKO — отступы,
сценарий — вертикальная схема с боковыми ветвями.

Запуск:  python scripts/make_figures.py   (рисунки в docs/figures/)
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from rdflib import URIRef

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gaussurg.app import KnowledgeApp  # noqa: E402
from gaussurg.config import GROUP_COLORS, GROUPS, SG  # noqa: E402

FIGURES = Path(__file__).resolve().parent.parent / "docs" / "figures"
plt.rcParams["font.family"] = "DejaVu Sans"


def save(fig, name: str) -> Path:
    FIGURES.mkdir(parents=True, exist_ok=True)
    path = FIGURES / name
    fig.savefig(path, dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  {path.name}")
    return path


def _box(ax, x, y, text, color, width=1.55, height=0.52, font=8.0, shape="round"):
    box = FancyBboxPatch(
        (x - width / 2, y - height / 2),
        width,
        height,
        boxstyle=f"{shape},pad=0.02,rounding_size=0.08",
        facecolor=color,
        edgecolor="#3A4553",
        linewidth=0.9,
        alpha=0.95,
        zorder=3,
    )
    ax.add_patch(box)
    ax.text(x, y, text, ha="center", va="center", fontsize=font, zorder=4)


def _arrow(ax, start, end, label="", dashed=False, color="#4A5563", offset=0.0):
    arrow = FancyArrowPatch(
        start,
        end,
        arrowstyle="-|>",
        mutation_scale=11,
        linewidth=1.0,
        color=color,
        linestyle="--" if dashed else "-",
        shrinkA=16,
        shrinkB=16,
        connectionstyle=f"arc3,rad={offset}",
        zorder=2,
    )
    ax.add_patch(arrow)
    if label:
        mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
        ax.text(
            mx,
            my,
            label,
            fontsize=6.4,
            color=color,
            ha="center",
            va="center",
            zorder=5,
            bbox=dict(facecolor="white", alpha=0.8, edgecolor="none", pad=0.6),
        )


def semantic_fragment(app: KnowledgeApp) -> None:
    """Фрагмент сети: шесть стадий, их артефакты, роли и правило."""
    import textwrap

    model = app.semnet.concept_map()
    stages = [
        SG.C_PrepareStage,
        SG.C_DepthStage,
        SG.C_ConvertStage,
        SG.C_TrainStage,
        SG.C_EvaluateStage,
        SG.C_RegisterStage,
    ]
    positions: dict[URIRef, tuple[float, float]] = {}
    for index, stage in enumerate(stages):
        positions[stage] = (index * 2.7, 0.0)
    positions.update(
        {
            SG.C_Clip: (-1.7, 2.2),
            SG.C_FrameSet: (0.7, 2.2),
            SG.C_DepthMaps: (3.0, 2.2),
            SG.C_FreeSurgsDataset: (5.7, 2.2),
            SG.C_Checkpoint: (8.1, 2.2),
            SG.C_MetricsJson: (10.5, 2.2),
            SG.C_ModelVersion: (13.5, 2.2),
            SG.C_Investigator: (0.7, -2.1),
            SG.C_MLEngineer: (6.8, -2.1),
            SG.C_Supervisor: (13.6, -2.2),
            SG.C_Gpu: (6.8, -1.0),
            SG.C_RegPromotion: (16.6, 0.9),
            SG.C_ModelPromotion: (16.6, -1.2),
            SG.C_ChampionAlias: (16.6, 2.4),
        }
    )
    edges = [
        (SG.C_Clip, SG.C_PrepareStage, "используется в"),
        (SG.C_PrepareStage, SG.C_FrameSet, "создаёт"),
        (SG.C_DepthStage, SG.C_DepthMaps, "создаёт"),
        (SG.C_ConvertStage, SG.C_FreeSurgsDataset, "создаёт"),
        (SG.C_TrainStage, SG.C_Checkpoint, "создаёт"),
        (SG.C_TrainStage, SG.C_Gpu, "использует"),
        (SG.C_EvaluateStage, SG.C_MetricsJson, "создаёт"),
        (SG.C_RegisterStage, SG.C_ModelVersion, "создаёт"),
        (SG.C_Investigator, SG.C_PrepareStage, "выполняет"),
        (SG.C_MLEngineer, SG.C_TrainStage, "выполняет"),
        (SG.C_MLEngineer, SG.C_RegisterStage, "выполняет"),
        (SG.C_RegPromotion, SG.C_ModelPromotion, "регламентирует"),
        (SG.C_ModelPromotion, SG.C_ChampionAlias, "создаёт"),
        (SG.C_RegisterStage, SG.C_RegPromotion, "регламентируется"),
        (SG.C_Supervisor, SG.C_ModelPromotion, "выполняет"),
    ]
    fig, ax = plt.subplots(figsize=(17.5, 8.0))
    for source, target, label in edges:
        if source in positions and target in positions:
            _arrow(ax, positions[source], positions[target], label)
    for stage_index in range(len(stages) - 1):
        _arrow(
            ax,
            positions[stages[stage_index]],
            positions[stages[stage_index + 1]],
            "",
            color="#9AA4AF",
            offset=-0.18,
        )
    for node, (x, y) in positions.items():
        concept = model[URIRef(str(node))]
        text = "\n".join(textwrap.wrap(concept.label, 15))
        lines = text.count("\n") + 1
        _box(
            ax,
            x,
            y,
            text,
            GROUP_COLORS.get(concept.group, "#DDDDDD"),
            width=2.15,
            height=0.62 + 0.26 * (lines - 1),
            font=7.4,
        )
    ax.set_xlim(-3.2, 18.4)
    ax.set_ylim(-3.2, 3.4)
    ax.set_title(
        "Рисунок 1 — Фрагмент семантической сети SurgSplat: стадии контура, "
        "их артефакты, участники и норматив (серые стрелки — «предшествует»)",
        fontsize=11,
    )
    ax.axis("off")
    handles = [
        plt.Line2D([], [], marker="s", linestyle="", markersize=11,
                   markerfacecolor=GROUP_COLORS[group], markeredgecolor="#3A4553",
                   label=GROUPS[group])
        for group in ("role", "process", "information", "physical", "rule", "system")
    ]
    ax.legend(handles=handles, loc="lower left", fontsize=8, frameon=False, ncol=2)
    save(fig, "fig1_semantic_fragment.png")


def ako_tree(app: KnowledgeApp) -> None:
    """Иерархия AKO с отступами: как дерево каталогов."""
    classes = {cls.iri: cls for cls in app.frames.frame_classes()}
    children: dict[URIRef | None, list[URIRef]] = {}
    for cls in classes.values():
        parent = cls.parents[0] if cls.parents and cls.parents[0] in classes else None
        children.setdefault(parent, []).append(cls.iri)
    rows: list[tuple[int, str]] = []

    def walk(parent: URIRef | None, depth: int) -> None:
        for iri in sorted(children.get(parent, []), key=lambda i: classes[i].label):
            rows.append((depth, classes[iri].label))
            walk(iri, depth + 1)

    walk(None, 0)
    row_height = 0.42
    height = max(6.0, len(rows) * row_height + 1.2)
    fig, ax = plt.subplots(figsize=(11.5, height))
    for index, (depth, label) in enumerate(rows):
        y = -index * row_height
        x = depth * 0.55
        ax.add_patch(
            plt.Rectangle((x - 0.06, y - 0.10), 0.12, 0.2, color="#4C78E8", zorder=3)
        )
        if depth:
            ax.plot([x - 0.32, x - 0.06], [y, y], color="#8C98A6", linewidth=0.8)
            ax.plot([x - 0.32, x - 0.32], [y + row_height, y], color="#8C98A6", linewidth=0.8)
        ax.text(
            x + 0.12,
            y,
            label,
            fontsize=8.4,
            va="center",
            color="#1F2430",
        )
    ax.set_xlim(-0.2, 5.4)
    ax.set_ylim(-len(rows) * row_height - 0.3, 0.6)
    ax.set_title(
        "Рисунок 2 — Иерархия AKO фреймовой модели (rdfs:subClassOf), "
        f"классов: {len(rows)}",
        fontsize=11.5,
    )
    ax.axis("off")
    save(fig, "fig2_ako_tree.png")


def scenario_scheme(app: KnowledgeApp, scenario, name: str, title: str) -> None:
    """Схема фрейм-сценария: основная цепочка сверху вниз и нетипичные ветви."""
    scenes = app.scenario.scenes(scenario)
    typical = [
        scene
        for scene in scenes
        if str(app.store.one(scene, SG.atypicalScene, "false")).lower() != "true"
    ]
    atypical = [scene for scene in scenes if scene not in typical]
    positions: dict[URIRef, tuple[float, float]] = {}
    for index, scene in enumerate(typical):
        positions[scene] = (0.0, -index * 1.25)
    for index, scene in enumerate(atypical):
        positions[scene] = (4.1, -1.0 - index * 1.25)
    fig, ax = plt.subplots(figsize=(12.5, 11.5))
    for scene in typical:
        label = f"{app.store.one(scene, SG.sceneNumber, '?')}. {app.store.label(scene)}"
        _box(ax, *positions[scene], label, "#E8F4EE", width=3.5, height=0.72, font=8.2)
    for scene in atypical:
        label = f"{app.store.one(scene, SG.sceneNumber, '?')}. {app.store.label(scene)}"
        _box(ax, *positions[scene], label, "#FDF0DC", width=3.5, height=0.72,
             font=8.2, shape="round")
    for index in range(len(typical) - 1):
        _arrow(
            ax,
            positions[typical[index]],
            positions[typical[index + 1]],
            "далее",
            color="#5A6472",
        )
    for scene in scenes:
        for transition in app.scenario.transitions(scene):
            _arrow(
                ax,
                positions[scene],
                positions[transition["target"]],
                f"по {transition['rule_id']}",
                dashed=True,
                color="#C05252",
            )
    ax.set_xlim(-2.6, 7.0)
    ax.set_ylim(-len(typical) * 1.25 - 0.4, 0.7)
    ax.set_title(title, fontsize=11)
    ax.axis("off")
    save(fig, name)


def metrics_curve() -> None:
    """Кривые метрик полного профиля (данные эксперимента)."""
    points = [
        (0, 18.4688, 0.7242, 0.4351),
        (5000, 17.3309, 0.7239, 0.4342),
        (10000, 17.8647, 0.7224, 0.3993),
        (15000, 18.5947, 0.7444, 0.3602),
        (20000, 19.2564, 0.7591, 0.3503),
        (25000, 20.5450, 0.7708, 0.3329),
        (30000, 21.5421, 0.7813, 0.3246),
    ]
    iterations = [p[0] for p in points]
    fig, ax1 = plt.subplots(figsize=(9.5, 5.2))
    ax1.plot(iterations, [p[1] for p in points], "o-", color="#2F5FD0", label="PSNR, дБ")
    ax1.set_xlabel("Итерация обучения")
    ax1.set_ylabel("PSNR, дБ", color="#2F5FD0")
    ax1.tick_params(axis="y", labelcolor="#2F5FD0")
    ax1.grid(alpha=0.25)
    ax2 = ax1.twinx()
    ax2.plot(iterations, [p[2] for p in points], "s--", color="#3FA66A", label="SSIM")
    ax2.plot(iterations, [p[3] for p in points], "^:", color="#D95C5C", label="LPIPS")
    ax2.set_ylabel("SSIM / LPIPS")
    lines = ax1.get_lines() + ax2.get_lines()
    ax1.legend(lines, [line.get_label() for line in lines], loc="center right", frameon=False)
    ax1.set_title(
        "Рисунок 4 — Метрики полного профиля cholec80-full по сетке 5000 итераций",
        fontsize=10.5,
    )
    save(fig, "fig4_metrics.png")


def control_curves() -> None:
    """Переходные процессы E3: кэш и восстановление."""
    cache = [0, 50, 80, 95]
    peak = [7800, 5400, 3900, 3300]
    recovery = [780, 650, 560, 100]
    fig, ax1 = plt.subplots(figsize=(9.5, 5.0))
    ax1.bar([c - 1.6 for c in cache], peak, width=3.2, color="#4C78E8",
            label="пиковая задержка, с")
    ax1.set_xlabel("Доля кэшированных стадий, %")
    ax1.set_ylabel("Пиковая задержка, с", color="#2F5FD0")
    ax1.tick_params(axis="y", labelcolor="#2F5FD0")
    ax1.set_xticks(cache)
    ax2 = ax1.twinx()
    ax2.plot(cache, recovery, "o-", color="#D95C5C", linewidth=2,
             label="время восстановления, с")
    ax2.set_ylabel("Время восстановления, с", color="#B03A3A")
    ax2.tick_params(axis="y", labelcolor="#B03A3A")
    ax1.set_title(
        "Рисунок 5 — Эксперимент E3: кэш сокращает пик задержки и время восстановления",
        fontsize=10.5,
    )
    ax1.grid(axis="y", alpha=0.25)
    handles = [ax1.patches[0], ax2.get_lines()[0]]
    ax1.legend(handles, ["пиковая задержка, с", "время восстановления, с"],
               loc="upper right", frameon=False)
    save(fig, "fig5_control_e3.png")


def screens_overview() -> None:
    """Схема четырёх экранов приложения и общей панели изменений."""
    fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5))
    screens = [
        (
            "Экран «Семантическая сеть»",
            [
                "фильтры: группы понятий · типы отношений",
                "граф сети, раскрашенный по группам",
                "карточка вершины: собственные и унаследованные свойства",
                "поиск пути BFS/DFS с подсветкой порядка обхода",
                "запрос по образцу SPARQL · проверка сети",
                "добавить вершину и связь (проверка по словарю)",
            ],
        ),
        (
            "Экран «Фреймы»",
            [
                "дерево классов по AKO · список экземпляров",
                "карточка фрейма в форме методички (U/S/R/O, демоны)",
                "создать класс и экземпляр · форма из слотов класса",
                "изменить слот — проверка SHACL",
                "удалить фрейм — висячие ссылки и каскад",
                "граф сети фреймов · переход к вершине сети",
            ],
        ),
        (
            "Экран «Сценарии»",
            [
                "список сценариев · схема сцен",
                "пройденные, текущая и невыбранные ветви",
                "запуск · один шаг · до конца · сброс",
                "слоты экземпляра сценария и журнал шагов",
                "вопрос пользователю, когда слот из диалога",
                "правило, выбравшее переход",
            ],
        ),
        (
            "Экран «Правила и вывод»",
            [
                "таблица правил <i, Q, P, A → B, N>",
                "карточка правила с текстом ядра SPARQL Update",
                "прямой вывод · сброс выводов и пересчёт",
                "обратный вывод от гипотезы с вопросами",
                "объяснение «как получено» · трасса в файл",
                "добавить правило: синтаксис и конфликты",
            ],
        ),
    ]
    for ax, (title, bullets) in zip(axes.flat, screens):
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        ax.add_patch(
            plt.Rectangle((0.2, 0.2), 7.6, 9.6, facecolor="#F7F9FC",
                          edgecolor="#3A4553", linewidth=1.2)
        )
        ax.text(0.5, 9.25, title, fontsize=11.5, fontweight="bold", va="center")
        for index, bullet in enumerate(bullets):
            y = 8.3 - index * 1.2
            ax.add_patch(
                plt.Rectangle((0.5, y - 0.35), 7.0, 0.75, facecolor="#E8F0FE",
                              edgecolor="#9AB0D6", linewidth=0.8)
            )
            ax.text(0.7, y, bullet, fontsize=8.6, va="center")
        ax.add_patch(
            plt.Rectangle((8.1, 0.2), 1.7, 9.6, facecolor="#FFF6E5",
                          edgecolor="#E8A33D", linewidth=1.2)
        )
        ax.text(8.95, 9.25, "Что\nизменилось", fontsize=9.5, ha="center", va="center")
        for index in range(5):
            ax.add_patch(
                plt.Rectangle((8.25, 7.3 - index * 1.3), 1.4, 0.85,
                              facecolor="#FDF0DC", edgecolor="#E8C48D", linewidth=0.6)
            )
        ax.axis("off")
    fig.suptitle(
        "Рисунок 6 — Четыре экрана приложения и общая панель «Что изменилось»",
        fontsize=13,
    )
    save(fig, "fig6_screens.png")


def main() -> None:
    app = KnowledgeApp(auto_save=False)
    scenarios = {app.store.label(s): s for s in app.scenario.scenarios()}
    print("Рисунки:")
    semantic_fragment(app)
    ako_tree(app)
    scenario_scheme(
        app,
        scenarios["Сквозной прогон эксперимента"],
        "fig3_scenario.png",
        "Рисунок 3 — Фрейм-сценарий «Сквозной прогон эксперимента»: "
        "зелёные сцены — основной путь, красный пунктир выбирает продукция",
    )
    metrics_curve()
    control_curves()
    screens_overview()
    scenario_scheme(
        app,
        scenarios["Реконструкция и клиническая приёмка кейса"],
        "fig7_clinical_scenario.png",
        "Рисунок 7 — Фрейм-сценарий «Реконструкция и клиническая приёмка кейса»",
    )
    print(f"Готово: {FIGURES}")


if __name__ == "__main__":
    main()
