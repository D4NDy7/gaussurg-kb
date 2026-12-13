"""Присоединённые процедуры и демоны.

Имя процедуры записано в графе знаний (аннотации ex:onAdded, ex:onRemoved,
ex:ifNeeded, ex:postAction), а код лежит здесь.  Вызов всегда идёт по имени:
программа не знает, какой слот какую процедуру вызывает.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any, Literal as TypingLiteral

from rdflib import Literal, URIRef
from rdflib.namespace import XSD

from .config import SG


def _stamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _new_event(app: Any, title: str, detail: str = "") -> URIRef:
    """Записать событие в журнал как фрейм-экземпляр артефакта."""
    iri = SG[f"EV-{uuid.uuid4().hex[:8]}"]
    graph = app.store.frames
    graph.add((iri, URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), SG.EventLogArtifact))
    graph.add((iri, URIRef("http://www.w3.org/2000/01/rdf-schema#label"), Literal(title, lang="ru")))
    graph.add((iri, SG.artifactPath, Literal(detail)))
    graph.add((iri, SG.created, Literal(datetime.now().strftime("%Y-%m-%d"))))
    graph.add((iri, SG.lastModifiedBy, Literal("демон")))
    if app.store.auto_save:
        app.store.save("frames")
    return iri


# ======================================================================
# IF-ADDED
# ======================================================================
def run_inference(app: Any, subject: URIRef, predicate: URIRef, value: Any) -> str | None:
    """Запустить прямой вывод после записи нового значения слота."""
    depth = getattr(app, "_inference_depth", 0)
    if depth > 0:
        return None
    app._inference_depth = depth + 1
    try:
        result = app.engine.run_forward(trace_name="demon", save=True, max_cycles=20)
    finally:
        app._inference_depth = depth
    if not result.fired:
        return (
            f"IF-ADDED run_inference: новых применимых правил нет "
            f"({_stamp()})"
        )
    return (
        f"IF-ADDED run_inference: сработали {', '.join(dict.fromkeys(result.fired))}; "
        f"новых заключений {len(result.conclusions)}"
    )


def recompute_fingerprint(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Пересчитать отпечаток набора кадров при изменении их числа."""
    graph = app.store.frames
    total = app.store.one(subject, SG.framesTotal, Literal(0))
    used = app.store.one(subject, SG.framesUsed, Literal(0))
    source = app.store.one(subject, SG.inputDir, Literal(""))
    digest = hashlib.sha1(f"{source}|{total}|{used}".encode("utf-8")).hexdigest()[:16]
    graph.remove((subject, SG.framesFingerprint, None))
    graph.add((subject, SG.framesFingerprint, Literal(digest)))
    if app.store.auto_save:
        app.store.save("frames")
    return f"IF-ADDED recompute_fingerprint: отпечаток набора = {digest}"


def check_data_contract(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Сверить число файлов потока с контрактом SCARED."""
    graph = app.store.frames
    flows = app.store.one(subject, SG.flowFiles)
    previous = app.store.one(subject, SG.previousStage)
    if flows is None or previous is None:
        return None
    frames = app.store.one(previous, SG.framesUsed)
    if frames is None:
        return None
    expected = int(frames) - 1
    ok = int(flows) == expected
    graph.remove((subject, SG.contractReady, None))
    graph.add((subject, SG.contractReady, Literal(ok, datatype=XSD.boolean)))
    if app.store.auto_save:
        app.store.save("frames")
    verdict = "выполнен" if ok else "нарушен"
    return (
        f"IF-ADDED check_data_contract: потоков {flows}, ожидалось {expected}, "
        f"контракт {verdict}"
    )


def apply_champion_alias(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Назначить алиас champion на продвинутую версию модели."""
    graph = app.store.frames
    promoted = app.store.one(subject, SG.promoted)
    if promoted is None or str(promoted).lower() != "true":
        return "IF-ADDED apply_champion_alias: версия не продвинута, алиас не меняется"
    version = app.store.one(subject, SG.versionNumber)
    psnr = app.store.one(subject, SG.modelPsnr)
    alias = SG.CHAMPION
    graph.remove((alias, SG.aliasVersion, None))
    graph.remove((alias, SG.aliasPsnr, None))
    if version is not None:
        graph.add((alias, SG.aliasVersion, version))
    if psnr is not None:
        graph.add((alias, SG.aliasPsnr, psnr))
    if app.store.auto_save:
        app.store.save("frames")
    return (
        f"IF-ADDED apply_champion_alias: champion → версия {version}, "
        f"PSNR {psnr}"
    )


# ======================================================================
# IF-REMOVED
# ======================================================================
def check_dangling_references(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Найти триплеты, которые после удаления узла остались висячими."""
    references = app.store.dangling_references(subject)
    if not references:
        return "IF-REMOVED check_dangling_references: висячих ссылок нет"
    lines = [
        f"{app.store.label(s)} → {app.store.label(p)}" for s, p, o in references[:6]
    ]
    _new_event(
        app,
        "Висячие ссылки после удаления",
        "; ".join(lines),
    )
    return (
        f"IF-REMOVED check_dangling_references: найдено ссылок {len(references)} "
        f"({'; '.join(lines)})"
    )


# ======================================================================
# IF-NEEDED
# ======================================================================
def estimate_cache_effect(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Оценить экономию времени от кэширования стадий (динамическая модель E2/E3)."""
    graph = app.store.frames
    share = app.store.one(SG["RUN-FULL-01"], SG.runCacheShare, Literal(0.0))
    total = 0.0
    for stage in app.store.frames.subjects(SG.stageDurationS, None):
        duration = app.store.one(stage, SG.stageDurationS)
        try:
            total += float(duration)
        except (TypeError, ValueError):
            continue
    saved = round(total * float(share), 1)
    graph.remove((subject, SG.cacheHitEstimate, None))
    graph.add((subject, SG.cacheHitEstimate, Literal(saved)))
    if app.store.auto_save:
        app.store.save("frames")
    return (
        f"IF-NEEDED estimate_cache_effect: при доле кэша {float(share):.2f} "
        f"экономия {saved} с из {round(total, 1)} с"
    )


#: Таблица E3: доля кэша → время восстановления, с
RECOVERY_TABLE = [(0.0, 780.0), (0.5, 650.0), (0.8, 560.0), (0.95, 100.0)]


def _interpolate(share: float) -> float:
    points = RECOVERY_TABLE
    if share <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= share <= x1:
            return y0 + (y1 - y0) * (share - x0) / (x1 - x0)
    return points[-1][1]


def estimate_recovery_time(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Оценить время восстановления контура по доле кэша (эксперимент E3)."""
    graph = app.store.frames
    share = app.store.one(SG["RUN-FULL-01"], SG.runCacheShare, Literal(0.0))
    seconds = round(_interpolate(float(share)), 1)
    graph.remove((subject, SG.expectedRecoveryS, None))
    graph.add((subject, SG.expectedRecoveryS, Literal(seconds)))
    if app.store.auto_save:
        app.store.save("frames")
    return (
        f"IF-NEEDED estimate_recovery_time: при доле кэша {float(share):.2f} "
        f"восстановление ≈ {seconds} с (таблица E3)"
    )


# ======================================================================
# Постусловия N продукционных правил
# ======================================================================
def log_event(app: Any, subject: URIRef, predicate: URIRef, value: Any) -> str | None:
    """Записать событие правила в журнал прогона (панель «Что изменилось»)."""
    title = f"Событие правила {app.store.label(subject)}"
    detail = str(value) if value is not None else "постусловие правила"
    app.journal.add("Постусловие", title, detail, source="правило")
    return f"постусловие log_event: событие «{title}» записано в журнал"


def log_promotion_decision(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Записать основание решения о продвижении в журнал и карточку модели."""
    rule = app.store.label(subject)
    app.journal.add(
        "Постусловие",
        f"Основание решения по правилу {rule}",
        str(value or "решение записано"),
        source="правило",
    )
    return f"постусловие log_promotion_decision: основание записано ({rule})"


def notify_supervisor(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Уведомить научного руководителя о готовом отчёте."""
    _new_event(app, "Уведомление научному руководителю", str(value or ""))
    return "постусловие notify_supervisor: руководитель уведомлён"


def publish_report(
    app: Any, subject: URIRef, predicate: URIRef, value: Any
) -> str | None:
    """Приложить отчёт к методическому хранилищу результатов."""
    _new_event(app, "Отчёт приложен к записке", str(value or ""))
    return "постусловие publish_report: отчёт приложен"


#: Реестр процедур: имя в графе → функция Python
PROCEDURES = {
    "run_inference": run_inference,
    "recompute_fingerprint": recompute_fingerprint,
    "check_data_contract": check_data_contract,
    "apply_champion_alias": apply_champion_alias,
    "check_dangling_references": check_dangling_references,
    "estimate_cache_effect": estimate_cache_effect,
    "estimate_recovery_time": estimate_recovery_time,
    "log_event": log_event,
    "log_promotion_decision": log_promotion_decision,
    "notify_supervisor": notify_supervisor,
    "publish_report": publish_report,
}


def names() -> list[str]:
    return sorted(PROCEDURES)
