"""Механизм вывода: продукции в форме <i, Q, P, A -> B, N>.

Прямой вывод идёт от данных: берём факты из графа, находим правила с
выполненными условиями, выбираем одно по объявленной стратегии разрешения
конфликта, исполняем запрос SPARQL Update и повторяем цикл.
Обратный вывод идёт от гипотезы: ищем правила, в заключении которых есть
нужный триплет, разбиваем цель на подцели и спрашиваем пользователя о
значениях слотов, которых нет в базе.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from rdflib import Literal, URIRef
from rdflib.namespace import RDF, XSD
from rdflib.term import Node

from .config import DEFAULT_KB_AUTHOR, LOG_DIR, SG
from .store import KnowledgeStore

VAR_RE = re.compile(r"\?([A-Za-z_][A-Za-z0-9_]*)")
PREFIX_RE = re.compile(r"PREFIX\s+([A-Za-z][A-Za-z0-9_-]*):\s*<([^>]+)>", re.I)
INSERT_RE = re.compile(r"INSERT\s*(?:DATA\s*)?\{", re.I)
FILTER_RE = re.compile(r"FILTER\s*\(", re.I)
NUM_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


@dataclass
class Rule:
    iri: URIRef
    rule_id: str
    scope: URIRef | None
    precondition: str
    core: str
    rule_text: str
    post_action: str
    priority: int
    specificity: int
    source: URIRef | None
    conflict_group: URIRef | None
    status: str = "active"
    recommendation: str = ""
    addressee: URIRef | None = None
    head: list[tuple] = field(default_factory=list)
    body: list[tuple] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return self.rule_id


@dataclass
class Cycle:
    number: int
    rule: str
    bindings: dict[str, str]
    added: list[tuple[str, str, str]]
    conflicts: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    matches: int = 1


@dataclass
class TraceResult:
    fired: list[str]
    conclusions: list[tuple[str, str, str]]
    cycles: list[Cycle]
    goal_reached: bool
    seconds: float
    trace_path: Path | None = None
    explanations: dict[str, list[dict]] = field(default_factory=dict)
    recommendations: list[dict] = field(default_factory=list)


@dataclass
class BackwardResult:
    hypothesis: tuple[str, str, str]
    proven: bool
    tree: dict
    asked: list[dict]
    seconds: float = 0.0
    trace_path: Path | None = None


class InferenceError(Exception):
    pass


# ======================================================================
# Разбор текста правил
# ======================================================================
def _cut_blocks(text: str) -> tuple[str, str]:
    match = INSERT_RE.search(text)
    if not match:
        raise InferenceError("в ядре правила нет части INSERT")
    start = match.end()
    depth = 1
    index = start
    while index < len(text) and depth:
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
        index += 1
    insert_text = text[start : index - 1]
    rest = text[index:]
    where_match = re.search(r"WHERE\s*\{", rest, re.I)
    if not where_match:
        raise InferenceError("в ядре правила нет части WHERE")
    start = where_match.end()
    depth = 1
    index = start
    while index < len(rest) and depth:
        if rest[index] == "{":
            depth += 1
        elif rest[index] == "}":
            depth -= 1
        index += 1
    where_text = rest[start : index - 1]
    return insert_text, where_text


def _strip_filters(block: str) -> tuple[str, list[str]]:
    filters: list[str] = []
    result: list[str] = []
    index = 0
    while index < len(block):
        match = FILTER_RE.match(block, index)
        if not match:
            result.append(block[index])
            index += 1
            continue
        depth = 1
        cursor = block.index("(", index) + 1
        start = cursor
        while cursor < len(block) and depth:
            if block[cursor] == "(":
                depth += 1
            elif block[cursor] == ")":
                depth -= 1
            cursor += 1
        filters.append(block[start : cursor - 1].strip())
        index = cursor
    return "".join(result), filters


def _tokens(block: str) -> list[str]:
    tokens: list[str] = []
    index = 0
    while index < len(block):
        char = block[index]
        if char.isspace():
            index += 1
            continue
        if char in ".{}":
            tokens.append(char)
            index += 1
            continue
        if char == '"':
            end = index + 1
            while end < len(block) and block[end] != '"':
                end += 2 if block[end] == "\\" else 1
            tokens.append(block[index : end + 1])
            index = end + 1
            continue
        if char in "<>":
            end = block.index(">", index) + 1
            tokens.append(block[index:end])
            index = end
            continue
        end = index
        while end < len(block) and not block[end].isspace() and block[end] not in ".{}":
            end += 1
        tokens.append(block[index:end])
        index = end
    return tokens


def parse_terms(block: str, prefixes: dict[str, str]) -> list[tuple]:
    """Разобрать простые триплетные образцы (с ';', ',', 'a')."""
    tokens = [t for t in _tokens(block) if t not in {".", "{", "}"}]
    triples: list[tuple] = []
    position = 0

    def term(token: str):
        token = token.strip()
        if token.startswith("?"):
            return ("var", token[1:])
        if token.startswith("<"):
            return ("iri", URIRef(token[1:-1]))
        if token.startswith('"'):
            text = token.strip('"')
            if "@" in text:
                body, lang = text.rsplit("@", 1)
                return ("lit", Literal(body, lang=lang))
            return ("lit", Literal(text))
        if NUM_RE.match(token):
            return ("lit", Literal(float(token), datatype=XSD.decimal))
        if token in {"true", "false"}:
            return ("lit", Literal(token == "true", datatype=XSD.boolean))
        if token == "a":
            return ("iri", RDF.type)
        if ":" in token:
            prefix, local = token.split(":", 1)
            base = prefixes.get(prefix)
            if base is None:
                return ("lit", Literal(token))
            return ("iri", URIRef(base + local))
        return ("lit", Literal(token))

    def parse_object():
        nonlocal position
        return term(tokens[position])

    while position < len(tokens):
        subject = term(tokens[position])
        position += 1
        while position < len(tokens):
            predicate = term(tokens[position])
            position += 1
            while position < len(tokens):
                obj = parse_object()
                position += 1
                triples.append((subject, predicate, obj))
                if position < len(tokens) and tokens[position] == ",":
                    position += 1
                    continue
                break
            if position < len(tokens) and tokens[position] == ";":
                position += 1
                if position < len(tokens) and tokens[position] in {".", "}"}:
                    break
                continue
            break
        if position < len(tokens) and tokens[position] == ".":
            position += 1
    return triples


def parse_rule(iri: URIRef, store: KnowledgeStore) -> Rule:
    core = str(store.one(iri, SG.core, Literal("")) or "")
    if not core.strip():
        raise InferenceError("у правила пустое ядро SPARQL Update")
    prefixes = {"sg": str(SG), "rdf": str(RDF), "xsd": str(XSD)}
    for prefix, base in PREFIX_RE.findall(core):
        prefixes[prefix] = base
    insert_text, where_text = _cut_blocks(core)
    body_text, filters = _strip_filters(where_text)
    scope = store.one(iri, SG.scope)
    return Rule(
        iri=iri,
        rule_id=str(store.one(iri, SG.ruleId, Literal(str(iri).rsplit("#", 1)[-1]))),
        scope=URIRef(str(scope)) if scope else None,
        precondition=str(store.one(iri, SG.precondition, Literal("")) or ""),
        core=core,
        rule_text=str(store.one(iri, SG.ruleText, Literal("")) or ""),
        post_action=str(store.one(iri, SG.postAction, Literal("")) or ""),
        priority=int(store.one(iri, SG.priority, Literal(1)) or 1),
        specificity=int(store.one(iri, SG.specificity, Literal(0)) or 0),
        source=store.one(iri, SG.source),
        conflict_group=store.one(iri, SG.conflictGroup),
        status=str(store.one(iri, SG.ruleStatus, Literal("active")) or "active"),
        recommendation=str(store.one(iri, SG.recommendation, Literal("")) or ""),
        addressee=store.one(iri, SG.addressee),
        head=parse_terms(insert_text, prefixes),
        body=parse_terms(body_text, prefixes),
        filters=filters,
    )


def core_to_select(core: str) -> str:
    """Превратить ядро UPDATE в SELECT, чтобы проверить условие без записи."""
    insert_text, where_text = _cut_blocks(core)
    prefix_text = "\n".join(
        f"PREFIX {p}: <{b}>" for p, b in PREFIX_RE.findall(core)
    )
    return f"{prefix_text}\nSELECT * WHERE {{ {where_text} }}"


# ======================================================================
# Механизм вывода
# ======================================================================
class InferenceEngine:
    def __init__(self, store: KnowledgeStore, app: Any | None = None) -> None:
        self.store = store
        self.app = app
        self.log_dir = Path(LOG_DIR)
        self.provenance: dict[tuple[str, str, str], dict] = {}
        self.trace: list[Cycle] = []

    # ------------------------------------------------------------------
    def rules(self, only_active: bool = True) -> list[Rule]:
        result: list[Rule] = []
        for iri in self.store.rules.subjects(RDF.type, SG.Rule):
            try:
                rule = parse_rule(iri, self.store)
            except InferenceError:
                continue
            if only_active and rule.status != "active":
                continue
            result.append(rule)
        return sorted(result, key=lambda r: -r.priority)

    def rule_by_id(self, rule_id: str) -> Rule | None:
        for rule in self.rules(only_active=False):
            if rule.rule_id == rule_id:
                return rule
        return None

    def rules_for_scope(self, scope: URIRef) -> list[Rule]:
        return [r for r in self.rules() if r.scope == scope]

    # ------------------------------------------------------------------
    def applicable(self, rule: Rule) -> list[dict[str, Node]]:
        """Найти подстановки, при которых условие A выполняется."""
        try:
            rows = self.store.select(core_to_select(rule.core))
        except Exception:  # noqa: BLE001 - битый запрос правила не должен ронять цикл
            return []
        return rows

    def _term_text(self, node: Node) -> str:
        return self.store.label(node)

    def detect_conflicts(
        self, candidates: list[tuple[Rule, dict[str, Node]]]
    ) -> list[dict]:
        """Пара правил, которые пишут один слот с разными значениями."""
        conclusions: dict[tuple[str, str], list[tuple[Rule, dict, str, Node, Node]]] = {}
        for rule, binding in candidates:
            for s, p, o in rule.head:
                subject = self._resolve(s, binding)
                predicate = self._resolve(p, binding) if p[0] == "var" else p[1]
                obj = self._resolve(o, binding) if o[0] == "var" else o[1]
                if subject is None or predicate is None:
                    continue
                key = (self._key(subject), self._key(predicate))
                conclusions.setdefault(key, []).append(
                    (rule, binding, self._key(obj), subject, predicate)
                )
        conflicts: list[dict] = []
        for (subject, predicate), items in conclusions.items():
            values = {value for _, _, value, _, _ in items}
            if len(values) > 1:
                conflicts.append(
                    {
                        "subject": subject,
                        "predicate": predicate,
                        "subject_iri": str(items[0][3]),
                        "predicate_iri": str(items[0][4]),
                        "rules": [rule.rule_id for rule, _, _, _, _ in items],
                        "values": {
                            rule.rule_id: value for rule, _, value, _, _ in items
                        },
                        "group": str(items[0][0].conflict_group or ""),
                    }
                )
                continue
            # конфликт с уже лежащим в графе значением того же слота:
            # правило собирается перезаписать вывод, сделанный раньше
            subject_node, predicate_node = items[0][3], items[0][4]
            new_value = items[0][2]
            for existing in self.store.frames.objects(subject_node, predicate_node):
                if self._key(existing) == new_value:
                    continue
                conflicts.append(
                    {
                        "subject": subject,
                        "predicate": predicate,
                        "subject_iri": str(subject_node),
                        "predicate_iri": str(predicate_node),
                        "rules": [rule.rule_id for rule, _, _, _, _ in items]
                        + ["(выведено ранее)"],
                        "values": {
                            **{
                                rule.rule_id: value
                                for rule, _, value, _, _ in items
                            },
                            "(выведено ранее)": self._key(existing),
                        },
                        "group": str(items[0][0].conflict_group or ""),
                        "overrides_existing": True,
                    }
                )
        return conflicts

    def _key(self, node: Node | None) -> str:
        if node is None:
            return ""
        return str(node).rsplit("#", 1)[-1]

    def _resolve(self, term, binding: dict[str, Node]) -> Node | None:
        if term[0] == "var":
            return binding.get(term[1])
        return term[1]

    def conflict_policy(self, conflict_group: URIRef | None) -> str:
        for policy in self.store.rules.subjects(RDF.type, SG.ConflictPolicy):
            group = self.store.one(policy, SG.conflictGroup)
            if group is not None and conflict_group is not None and group == conflict_group:
                return str(self.store.one(policy, SG.strategy, Literal("priority")))
        return "priority"

    def order_candidates(
        self, candidates: list[tuple[Rule, dict[str, Node]]]
    ) -> list[tuple[Rule, dict[str, Node]]]:
        return sorted(
            candidates,
            key=lambda item: (-item[0].priority, -item[0].specificity, item[0].rule_id),
        )

    # ------------------------------------------------------------------
    def run_forward(
        self,
        max_cycles: int = 40,
        goal: tuple | None = None,
        goal_check: Callable[[], bool] | None = None,
        trace_name: str = "forward",
        scope: URIRef | None = None,
        save: bool = True,
    ) -> TraceResult:
        start = datetime.now()
        self.trace = []
        self.provenance.clear()
        self.last_recommendations: list[dict] = []
        fired: list[str] = []
        conclusions: list[tuple[str, str, str]] = []
        recommendations: list[dict] = []

        rules = self.rules_for_scope(scope) if scope is not None else self.rules()
        tried: set[tuple[str, tuple]] = set()
        #: (rule_id, subject, predicate), проигравшие конфликт по стратегии
        suppressed: set[tuple[str, str, str]] = set()
        for cycle_number in range(1, max_cycles + 1):
            if goal_check is not None and goal_check():
                break
            candidates: list[tuple[Rule, dict[str, Node]]] = []
            dominated: list[tuple[Rule, dict[str, Node]]] = []
            match_counts: dict[str, int] = {}
            for rule in rules:
                bindings = self.applicable(rule)
                match_counts.setdefault(rule.rule_id, len(bindings))
                for binding in bindings:
                    signature = (rule.rule_id, tuple(sorted((k, str(v)) for k, v in binding.items())))
                    if signature in tried:
                        continue
                    if any(
                        (rule.rule_id,) + key in suppressed
                        for key in self._head_keys(rule, binding)
                    ):
                        tried.add(signature)
                        continue
                    if self._head_satisfied(rule, binding):
                        tried.add(signature)
                        continue
                    if self._outranked(rule, binding):
                        # правило уступает конкуренту с большим приоритетом:
                        # в вывод не идёт, но конфликт показывается в трассе
                        dominated.append((rule, binding))
                        tried.add(signature)
                        continue
                    candidates.append((rule, binding))
                    break
            # правила из другой сферы применения не участвуют
            candidates = [
                (rule, binding)
                for rule, binding in candidates
                if scope is None or rule.scope == scope or rule.scope is None
            ]
            if not candidates:
                break
            candidates = self.order_candidates(candidates)
            conflicts = self.detect_conflicts(candidates + dominated)
            winner = candidates[0][0].rule_id
            for conflict in conflicts:
                policy = self.conflict_policy(
                    next(
                        (
                            rule.conflict_group
                            for rule, _ in candidates
                            if rule.rule_id in conflict["rules"] and rule.conflict_group
                        ),
                        None,
                    )
                )
                conflict["policy"] = policy
                # проигравший конфликт больше не может записать этот слот
                for rule, binding in candidates:
                    if rule.rule_id not in conflict["rules"] or rule.rule_id == winner:
                        continue
                    for subject, predicate in self._head_keys(rule, binding):
                        if (
                            subject == conflict["subject_iri"]
                            and predicate == conflict["predicate_iri"]
                        ):
                            suppressed.add((rule.rule_id, subject, predicate))

            rule, binding = candidates[0]
            tried.add(
                (rule.rule_id, tuple(sorted((k, str(v)) for k, v in binding.items())))
            )
            # победитель конфликта единолично владеет слотом: прежнее значение
            # того же слота снимается, чтобы в графе не осталось двух решений
            winner_keys = {
                (str(self._resolve(s, binding)), str(self._resolve(p, binding)))
                for s, p, _ in rule.head
                if self._resolve(s, binding) is not None
                and self._resolve(p, binding) is not None
            }
            for conflict in conflicts:
                if rule.rule_id not in conflict["rules"]:
                    continue
                if (conflict["subject_iri"], conflict["predicate_iri"]) not in winner_keys:
                    continue
                subject_node = URIRef(conflict["subject_iri"])
                predicate_node = URIRef(conflict["predicate_iri"])
                for _, _, obj in rule.head:
                    value = self._resolve(obj, binding) if obj[0] == "var" else obj[1]
                    if value is None:
                        continue
                    if str(self._resolve(
                        next(s for s, p, o in rule.head if o is obj), binding
                    )) != conflict["subject_iri"]:
                        continue
                    for existing in list(
                        self.store.frames.objects(subject_node, predicate_node)
                    ):
                        if existing != value:
                            self.store.frames.remove(
                                (subject_node, predicate_node, existing)
                            )
            added, removed = self.store.apply_update(
                "frames", self._restricted_core(rule, binding)[0], save=False
            )
            key = rule.rule_id
            fired.append(key)
            for triple in added:
                conclusions.append(
                    (
                        self.store.label(triple[0]),
                        self.store.label(triple[1]),
                        self.store.label(triple[2]),
                    )
                )
                self.provenance[
                    (str(triple[0]), str(triple[1]), str(triple[2]))
                ] = {
                    "rule": rule.rule_id,
                    "cycle": cycle_number,
                    "bindings": {k: str(v) for k, v in binding.items()},
                    "scope": self.store.label(rule.scope) if rule.scope else "",
                }
            skipped = [
                {"rule": r.rule_id, "reason": "уступил по приоритету"}
                for r, _ in candidates[1:]
            ]
            cycle = Cycle(
                number=cycle_number,
                rule=key,
                bindings={
                    k: self.store.label(v) if isinstance(v, URIRef) else str(v)
                    for k, v in binding.items()
                },
                added=[
                    (self.store.label(s), self.store.label(p), self.store.label(o))
                    for s, p, o in added
                ],
                conflicts=conflicts,
                skipped=skipped,
                matches=match_counts.get(key, 1),
            )
            self.trace.append(cycle)
            if rule.recommendation:
                recommendations.append(
                    {
                        "rule": rule.rule_id,
                        "text": rule.recommendation,
                        "rule_text": rule.rule_text,
                        "addressee": self.store.label(rule.addressee)
                        if rule.addressee
                        else "",
                        "bindings": cycle.bindings,
                        "basis": "; ".join(" — ".join(t) for t in cycle.added[:3]),
                    }
                )
            if self._post_action(rule):
                cycle.added.append(("—", "постусловие", rule.post_action))

        if save:
            self.store.save("frames")
        self.last_recommendations = recommendations
        seconds = (datetime.now() - start).total_seconds()
        trace_path = self.save_trace(trace_name)
        return TraceResult(
            fired=fired,
            conclusions=conclusions,
            cycles=self.trace,
            goal_reached=bool(goal_check and goal_check()),
            seconds=seconds,
            trace_path=trace_path,
            explanations={k: self.explain_by_provenance(k) for k in []},
            recommendations=recommendations,
        )

    def _outranked(self, rule: Rule, binding: dict[str, Node]) -> bool:
        """Правило уступает конкуренту из той же группы конфликта.

        Проверка идёт по графу, а не по истории прогона: если конкурент с
        большим приоритетом применим к тому же фрейму и пишет другое значение
        того же слота, уступающее правило не перезаписывает принятое решение.
        """
        if rule.conflict_group is None or not rule.head:
            return False
        predicates = {str(p[1]) for _, p, _ in rule.head if p[0] != "var"}
        objects = {str(o[1]) for _, _, o in rule.head if o[0] != "var"}
        if not predicates:
            return False
        head_subject = rule.head[0][0]
        subject = binding.get(head_subject[1]) if head_subject[0] == "var" else head_subject[1]
        if subject is None:
            return False
        for other in self.rules():
            if other.iri == rule.iri or other.conflict_group != rule.conflict_group:
                continue
            if other.priority <= rule.priority:
                continue
            other_predicates = {
                str(p[1]) for _, p, _ in other.head if p[0] != "var"
            }
            other_objects = {str(o[1]) for _, _, o in other.head if o[0] != "var"}
            if not (predicates & other_predicates):
                continue
            if other_objects and other_objects == objects:
                continue
            other_subject = other.head[0][0]
            for row in self.applicable(other):
                if other_subject[0] != "var" or row.get(other_subject[1]) == subject:
                    return True
        return False

    def _head_satisfied(self, rule: Rule, binding: dict[str, Node]) -> bool:
        """Все триплеты заключения уже есть в графе — правило ничего не добавит."""
        if not rule.head:
            return False
        for s, p, o in rule.head:
            subject = binding.get(s[1]) if s[0] == "var" else s[1]
            predicate = binding.get(p[1]) if p[0] == "var" else p[1]
            obj = binding.get(o[1]) if o[0] == "var" else o[1]
            if subject is None or predicate is None or obj is None:
                return False
            if (subject, predicate, obj) in self.store.frames:
                continue
            # литерал мог быть записан с другим типом: сравниваем по значению
            candidates = list(self.store.frames.objects(subject, predicate))
            if any(self._same_value(candidate, obj) for candidate in candidates):
                continue
            return False
        return True

    def _same_value(self, left: Node, right: Node) -> bool:
        if left == right:
            return True
        if isinstance(left, Literal) and isinstance(right, Literal):
            return str(left) == str(right)
        return False

    def _head_keys(self, rule: Rule, binding: dict[str, Node]) -> set[tuple[str, str]]:
        keys: set[tuple[str, str]] = set()
        for s, p, _ in rule.head:
            subject = binding.get(s[1]) if s[0] == "var" else s[1]
            predicate = binding.get(p[1]) if p[0] == "var" else p[1]
            if subject is None or predicate is None:
                continue
            keys.add((str(subject), str(predicate)))
        return keys

    def _restricted_core(
        self, rule: Rule, binding: dict[str, Node]
    ) -> tuple[str, dict[str, Node]]:
        """Ограничить ядро выбранной подстановкой.

        SPARQL Update исполняет INSERT для всех совпадений WHERE. Для правил
        группы конфликта это дало бы решения сразу по нескольким фреймам,
        поэтому в WHERE добавляется VALUES с конкретным субъектом.
        """
        if rule.conflict_group is None or not rule.head:
            return rule.core, binding
        head_subject = rule.head[0][0]
        if head_subject[0] != "var":
            return rule.core, binding
        subject = binding.get(head_subject[1])
        if subject is None:
            return rule.core, binding
        text = rule.core.rstrip()
        if not text.endswith("}"):
            return rule.core, binding
        body = text[:-1]
        if "WHERE" not in body.upper():
            return rule.core, binding
        restricted = f"{body}  VALUES ?{head_subject[1]} {{ <{subject}> }}\n}}"
        return restricted, binding

    def _post_action(self, rule: Rule) -> bool:
        if not rule.post_action or self.app is None:
            return False
        procedure = getattr(self.app, "procedures", {}).get(rule.post_action)
        if procedure is None:
            return False
        procedure(self.app, rule.iri, SG.postAction, Literal(rule.post_action))
        return True

    # ------------------------------------------------------------------
    def explain_triple(self, triple: tuple[Node, Node, Node]) -> list[dict]:
        """Показать, какими правилами и фактами получен триплет."""
        key = (str(triple[0]), str(triple[1]), str(triple[2]))
        chain: list[dict] = []
        seen: set[tuple[str, str, str]] = set()
        pending = [key]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            prov = self.provenance.get(current)
            if not prov:
                chain.append(
                    {
                        "triple": current,
                        "rule": None,
                        "note": "факт из базы знаний",
                    }
                )
                continue
            rule = self.rule_by_id(prov["rule"])
            chain.append(
                {
                    "triple": current,
                    "rule": prov["rule"],
                    "cycle": prov["cycle"],
                    "scope": prov["scope"],
                    "precondition": rule.precondition if rule else "",
                    "rule_text": rule.rule_text if rule else "",
                    "source": self.store.label(rule.source) if rule and rule.source else "",
                    "bindings": prov["bindings"],
                }
            )
            if rule is not None:
                for s, p, o in rule.body:
                    if s[0] == "var" and s[1] in prov["bindings"]:
                        subject = prov["bindings"][s[1]]
                    elif s[0] == "var":
                        continue
                    else:
                        subject = str(s[1])
                    predicate = str(p[1]) if p[0] != "var" else ""
                    if o[0] == "var" and o[1] in prov["bindings"]:
                        obj = prov["bindings"][o[1]]
                    elif o[0] == "var":
                        continue
                    else:
                        obj = str(o[1])
                    pending.append((subject, predicate, obj))
        return chain

    def explain_by_provenance(self, key: tuple[str, str, str]) -> list[dict]:
        return self.explain_triple((URIRef(key[0]), URIRef(key[1]), key[2]))

    def explanations_for(self, triples: list[tuple[str, str, str]]) -> dict:
        return {
            " — ".join(t): self.explain_by_provenance(t) for t in triples
        }

    # ------------------------------------------------------------------
    def save_trace(self, name: str = "forward") -> Path:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        text_path = self.log_dir / f"trace_{name}.txt"
        with text_path.open("w", encoding="utf-8") as fh:
            fh.write("ТРАССА ПРЯМОГО ВЫВОДА\n")
            fh.write(f"Сформирована: {datetime.now():%Y-%m-%d %H:%M:%S}\n")
            fh.write("=" * 72 + "\n")
            if not self.trace:
                fh.write("Применимых правил не найдено.\n")
            for cycle in self.trace:
                fh.write(f"Цикл {cycle.number}: сработало {cycle.rule}\n")
                if cycle.bindings:
                    fh.write(
                        "  подстановка: "
                        + ", ".join(f"?{k}={v}" for k, v in cycle.bindings.items())
                        + f"; всего подстановок: {cycle.matches}\n"
                    )
                for s, p, o in cycle.added:
                    fh.write(f"  + {s} — {p} — {o}\n")
                for conflict in cycle.conflicts:
                    fh.write(
                        f"  конфликт: {conflict['subject']} — {conflict['predicate']} "
                        f"пишут {', '.join(conflict['rules'])}; "
                        f"стратегия {conflict.get('policy', 'priority')}\n"
                    )
            if getattr(self, "last_recommendations", None):
                fh.write("\nРЕКОМЕНДАЦИИ ПО ИТОГАМ ВЫВОДА\n")
                for item in self.last_recommendations:
                    fh.write(
                        f"  {item['text']} "
                        f"(кому: {item['addressee'] or 'пользователю'}; "
                        f"основание: правило {item['rule']} — {item['rule_text']}; "
                        f"факты: {item['basis']})\n"
                    )
            fh.write("=" * 72 + "\n")
        (self.log_dir / f"trace_{name}.json").write_text(
            json.dumps(
                {
                    "cycles": [
                        {
                            "number": c.number,
                            "rule": c.rule,
                            "bindings": c.bindings,
                            "added": c.added,
                            "conflicts": c.conflicts,
                        }
                        for c in self.trace
                    ]
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return text_path

    # ==================================================================
    # Обратный вывод
    # ==================================================================
    def run_backward(
        self,
        hypothesis: tuple[Node, Node, Node],
        ask: Callable[[dict], Any] | None = None,
        max_depth: int = 6,
        trace_name: str = "backward",
    ) -> BackwardResult:
        start = datetime.now()
        asked: list[dict] = []
        # гипотеза принимается как триплет терминов: приводим к внутренней форме
        normalized = tuple(
            ("var", str(term)[1:]) if str(term).startswith("?") else ("iri", term)
            for term in hypothesis
        )
        tree: dict = {"goal": self._triple_text_terms(normalized), "children": []}

        def prove(goal: tuple, depth: int, parent: dict, seen: set) -> bool:
            text = self._triple_text_terms(goal)
            if depth > max_depth or text in seen:
                parent["children"].append(
                    {"goal": text, "result": "глубина исчерпана", "children": []}
                )
                return False
            seen = seen | {text}
            ground = all(term[0] != "var" for term in goal)
            if ground and (goal[0][1], goal[1][1], goal[2][1]) in self.store.dataset:
                parent["children"].append(
                    {"goal": text, "result": "факт в базе знаний", "children": []}
                )
                return True
            node = {"goal": text, "children": [], "result": "не выведено"}
            parent["children"].append(node)
            for rule in self.rules():
                unified = self._unify_head(rule, goal)
                if unified is None:
                    continue
                binding = unified
                if not self._check_body(rule, binding, depth, node, asked, ask, seen):
                    continue
                node["result"] = f"выведено правилом {rule.rule_id}"
                node["rule"] = rule.rule_id
                node["rule_text"] = rule.rule_text
                node["scope"] = self.store.label(rule.scope) if rule.scope else ""
                node["source"] = self.store.label(rule.source) if rule.source else ""
                return True
            return False

        proven = prove(normalized, 0, tree, set())
        seconds = (datetime.now() - start).total_seconds()
        path = self.log_dir / f"trace_{trace_name}.txt"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            fh.write("ТРАССА ОБРАТНОГО ВЫВОДА\n")
            fh.write(f"Гипотеза: {self._triple_text(hypothesis)}\n")
            fh.write(f"Результат: {'доказана' if proven else 'не доказана'}\n")
            fh.write("=" * 72 + "\n")
            self._write_tree(fh, tree, 0)
            if asked:
                fh.write("\nЗапрошенные значения:\n")
                for item in asked:
                    fh.write(
                        f"  {item['question']} → {item['answer']} "
                        f"(цель: {item['goal']})\n"
                    )
        return BackwardResult(
            hypothesis=self._triple_text(hypothesis),
            proven=proven,
            tree=tree,
            asked=asked,
            seconds=seconds,
            trace_path=path,
        )

    def _write_tree(self, handle, node: dict, depth: int) -> None:
        handle.write("  " * depth + f"- {node.get('goal')} [{node.get('result')}]\n")
        for child in node.get("children", []):
            self._write_tree(handle, child, depth + 1)

    def _unify_head(self, rule: Rule, goal: tuple) -> dict[str, Node] | None:
        for head_s, head_p, head_o in rule.head:
            binding: dict[str, Node] = {}
            candidates = [(head_s, goal[0]), (head_p, goal[1]), (head_o, goal[2])]
            ok = True
            for pattern, actual in candidates:
                if pattern[0] == "var":
                    if pattern[1] in binding:
                        if binding[pattern[1]] != actual[1]:
                            ok = False
                            break
                    else:
                        binding[pattern[1]] = actual[1]
                elif pattern[1] != actual[1]:
                    ok = False
                    break
            if ok:
                return binding
        return None

    def _check_body(
        self,
        rule: Rule,
        binding: dict[str, Node],
        depth: int,
        node: dict,
        asked: list,
        ask: Callable | None,
        seen: set,
    ) -> bool:
        solution: dict[str, Node] = dict(binding)
        for s, p, o in rule.body:
            pattern = []
            for term in (s, p, o):
                if term[0] == "var":
                    pattern.append(solution.get(term[1]))
                else:
                    pattern.append(term[1])
            subject, predicate, obj = pattern
            if predicate is None:
                return False
            if subject is not None and obj is not None:
                found = (subject, predicate, obj) in self.store.dataset
                if found:
                    node.setdefault("subgoals", []).append(
                        {
                            "goal": self._triple_text_terms(
                                (("iri", subject), ("iri", predicate), ("iri", obj))
                            ),
                            "result": "факт",
                        }
                    )
                    continue
                # попробовать доказать подцель через другие правила
                sub_goal = (("iri", subject), ("iri", predicate), ("iri", obj))
                sub_node = {"goal": self._triple_text_terms(sub_goal), "children": []}
                node.setdefault("children", []).append(sub_node)
                if not self._prove_ground(sub_goal, depth + 1, sub_node, asked, ask, seen):
                    if not self._ask_value(subject, predicate, node, asked, ask, rule):
                        return False
                    solution_for_ask = list(
                        self.store.dataset.objects(subject, predicate)
                    )
                    if not solution_for_ask:
                        return False
                continue
            # есть переменные: ищем в графе
            rows = list(self.store.dataset.triples((subject, predicate, obj)))
            if rows:
                first = rows[0]
                for term, value in zip((s, p, o), first):
                    if term[0] == "var":
                        solution[term[1]] = value
                continue
            # нет факта: если определяем неизвестное значение слота — спросим
            if subject is not None and obj is None and o[0] == "var":
                if not self._ask_value(
                    subject, predicate, node, asked, ask, rule, variable=o[1]
                ):
                    return False
                continue
            return False
        return self._check_filters(rule.filters, solution)

    def _prove_ground(
        self, goal: tuple, depth: int, node: dict, asked: list, ask, seen: set
    ) -> bool:
        text = self._triple_text_terms(goal)
        if depth > 10 or text in seen:
            return False
        seen = seen | {text}
        if (goal[0][1], goal[1][1], goal[2][1]) in self.store.dataset:
            node["result"] = "факт"
            return True
        for rule in self.rules():
            binding = self._unify_head(rule, goal)
            if binding is None:
                continue
            if self._check_body(rule, binding, depth, node, asked, ask, seen):
                node["result"] = f"выведено правилом {rule.rule_id}"
                node["rule"] = rule.rule_id
                return True
        return False

    def _ask_value(
        self,
        subject: Node,
        predicate: Node,
        node: dict,
        asked: list,
        ask: Callable | None,
        rule: Rule,
        variable: str | None = None,
    ) -> bool:
        if ask is None:
            asked.append(
                {
                    "subject": str(subject),
                    "subject_label": self.store.label(subject),
                    "predicate": str(predicate),
                    "predicate_label": self.store.label(predicate),
                    "goal": node.get("goal", ""),
                    "rule": rule.rule_id,
                    "question": (
                        f"Чему равно значение слота «{self.store.label(predicate)}» "
                        f"у фрейма «{self.store.label(subject)}»?"
                    ),
                    "answer": None,
                }
            )
            node.setdefault("subgoals", []).append(
                {
                    "goal": f"{self.store.label(subject)} — {self.store.label(predicate)} — ?",
                    "result": "нужно значение из диалога",
                }
            )
            return False
        question = {
            "subject": str(subject),
            "subject_label": self.store.label(subject),
            "predicate": str(predicate),
            "predicate_label": self.store.label(predicate),
            "goal": node.get("goal", ""),
            "rule": rule.rule_id,
            "question": (
                f"Чему равно значение слота «{self.store.label(predicate)}» "
                f"у фрейма «{self.store.label(subject)}»?"
            ),
        }
        raw = ask(question)
        if raw is None or str(raw).strip() == "":
            asked.append({**question, "answer": "нет ответа"})
            return False
        value = self._literal_for(predicate, str(raw))
        self.store.frames.add((subject, predicate, value))
        self.store.save("frames")
        asked.append({**question, "answer": str(value)})
        node.setdefault("subgoals", []).append(
            {
                "goal": f"{self.store.label(subject)} — {self.store.label(predicate)} — {value}",
                "result": "получено из диалога",
            }
        )
        return True

    def _literal_for(self, predicate: Node, raw: str) -> Node:
        from .frames import FrameModel

        if self.app is not None:
            return FrameModel(self.store, self.app)._coerce_literal(
                URIRef(str(predicate)), raw
            )
        return Literal(raw)

    def _check_filters(self, filters: list[str], solution: dict[str, Node]) -> bool:
        for expression in filters:
            for part in re.split(r"\s*(?:&&|\|\|)\s*", expression):
                if not self._eval_comparison(part.strip(), solution):
                    return False
        return True

    def _eval_comparison(self, expression: str, solution: dict[str, Node]) -> bool:
        match = re.match(
            r"^\s*(.+?)\s*(>=|<=|!=|>|<|=)\s*(.+?)\s*$", expression
        )
        if not match:
            return True
        left, operator, right = match.groups()

        def value(token: str):
            token = token.strip()
            if token.startswith("?"):
                return solution.get(token[1:])
            if NUM_RE.match(token):
                return Literal(float(token), datatype=XSD.decimal)
            return Literal(token.strip('"'))

        lval, rval = value(left), value(right)
        if lval is None or rval is None:
            return False
        try:
            lnum, rnum = float(lval), float(rval)
            return {
                ">": lnum > rnum,
                "<": lnum < rnum,
                ">=": lnum >= rnum,
                "<=": lnum <= rnum,
                "=": lnum == rnum,
                "!=": lnum != rnum,
            }[operator]
        except (TypeError, ValueError):
            ltext, rtext = str(lval), str(rval)
            return {
                ">": ltext > rtext,
                "<": ltext < rtext,
                ">=": ltext >= rtext,
                "<=": ltext <= rtext,
                "=": ltext == rtext,
                "!=": ltext != rtext,
            }[operator]

    def _triple_text(self, triple: tuple[Node, Node, Node]) -> str:
        return " — ".join(self.store.label(t) for t in triple)

    def _triple_text_terms(self, triple: tuple) -> str:
        parts = []
        for term in triple:
            if term[0] == "var":
                parts.append(f"?{term[1]}")
            else:
                parts.append(self.store.label(term[1]))
        return " — ".join(parts)

    # ==================================================================
    # Проверка нового правила
    # ==================================================================
    def validate_core(self, core: str) -> tuple[bool, str]:
        try:
            insert_text, where_text = _cut_blocks(core)
        except InferenceError as exc:
            return False, str(exc)
        if not insert_text.strip():
            return False, "часть INSERT пуста"
        try:
            self.store.select(core_to_select(core))
        except Exception as exc:  # noqa: BLE001 - синтаксис проверяет rdflib
            return False, f"синтаксис запроса: {exc}"
        prefixes = {"sg": str(SG)}
        for prefix, base in PREFIX_RE.findall(core):
            prefixes[prefix] = base
        for s, p, o in parse_terms(insert_text, prefixes):
            if p[0] != "var" and p[1] not in {SG.label, RDF.type}:
                declared = (
                    (p[1], None, None) in self.store.frames
                    or (p[1], RDF.type, None) in self.store.frames
                )
                if not declared:
                    return False, f"свойство {self.store.label(p[1])} не объявлено в графе фреймов"
        return True, "синтаксис и ссылки на свойства корректны"

    def conflicts_with_existing(
        self, cores: str, exclude: URIRef | None = None
    ) -> list[dict]:
        """Найти правила, которые пишут тот же слот другого фрейма."""
        insert_text, _ = _cut_blocks(cores)
        prefixes = {"sg": str(SG)}
        for prefix, base in PREFIX_RE.findall(cores):
            prefixes[prefix] = base
        head = parse_terms(insert_text, prefixes)
        known = {str(p[1]) for _, p, _ in head if p[0] != "var"}
        found: list[dict] = []
        for rule in self.rules(only_active=False):
            if exclude is not None and rule.iri == exclude:
                continue
            rule_predicates = {str(p[1]) for _, p, _ in rule.head if p[0] != "var"}
            if known & rule_predicates:
                found.append(
                    {
                        "rule": rule.rule_id,
                        "priority": rule.priority,
                        "predicates": sorted(
                            self.store.label(p) for p in known & rule_predicates
                        ),
                    }
                )
        return found

    def add_rule(
        self,
        rule_id: str,
        scope: URIRef | None,
        precondition: str,
        core: str,
        rule_text: str,
        post_action: str,
        priority: int,
        specificity: int,
        source: URIRef | None,
        conflict_group: URIRef | None = None,
        recommendation: str = "",
        addressee: URIRef | None = None,
        author: str = DEFAULT_KB_AUTHOR,
    ) -> Rule:
        ok, message = self.validate_core(core)
        if not ok:
            raise InferenceError(message)
        from .frames import FrameModel

        iri = FrameModel(self.store, self.app).new_iri(rule_id, "R")
        graph = self.store.rules
        graph.add((iri, RDF.type, SG.Rule))
        graph.add((iri, SG.ruleId, Literal(rule_id)))
        graph.add((iri, RDFS_LABEL, Literal(rule_id)))
        if scope is not None:
            graph.add((iri, SG.scope, scope))
        graph.add((iri, SG.precondition, Literal(precondition, lang="ru")))
        graph.add((iri, SG.core, Literal(core)))
        graph.add((iri, SG.ruleText, Literal(rule_text, lang="ru")))
        graph.add((iri, SG.postAction, Literal(post_action)))
        graph.add((iri, SG.priority, Literal(priority, datatype=XSD.integer)))
        graph.add((iri, SG.specificity, Literal(specificity, datatype=XSD.integer)))
        graph.add((iri, SG.ruleStatus, Literal("active")))
        if source is not None:
            graph.add((iri, SG.source, source))
        if conflict_group is not None:
            graph.add((iri, SG.conflictGroup, conflict_group))
        if recommendation:
            graph.add((iri, SG.recommendation, Literal(recommendation, lang="ru")))
        if addressee is not None:
            graph.add((iri, SG.addressee, addressee))
        self.store.save("rules")
        return parse_rule(iri, self.store)


RDFS_LABEL = URIRef("http://www.w3.org/2000/01/rdf-schema#label")
