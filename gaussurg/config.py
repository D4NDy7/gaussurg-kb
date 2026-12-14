"""Конфигурация приложения GaussSurg KB."""
from __future__ import annotations

import os
from pathlib import Path

from rdflib import Namespace, URIRef

BASE_DIR = Path(__file__).resolve().parent.parent

#: Каталог базы знаний.  Может быть переопределён переменной окружения,
#: чтобы тесты и демонстрации работали на копии, не портя поставляемую базу.
KB_DIR = Path(os.environ.get("GAUSSURG_KB", BASE_DIR / "kb")).resolve()

LOG_DIR = Path(os.environ.get("GAUSSURG_LOGS", BASE_DIR / "logs")).resolve()

#: Именованные графы базы знаний.  Семантическая сеть и фреймовая модель
#: лежат в разных именованных графах одного хранилища и связаны явными
#: ссылками sg:frame / sg:semanticConcept.
GRAPH_FILES = {
    "vocab": "vocab.ttl",
    "semantic": "semantic.ttl",
    "frames": "frames.ttl",
    "rules": "rules.ttl",
    "scenarios": "scenarios.ttl",
    "shapes": "shapes.ttl",
}

GRAPH_URIS = {
    name: URIRef(f"urn:kb:{name}") for name in GRAPH_FILES
}

SG = Namespace("http://example.org/gaussurg#")

RDF = Namespace("http://www.w3.org/1999/02/22-rdf-syntax-ns#")
RDFS = Namespace("http://www.w3.org/2000/01/rdf-schema#")
OWL = Namespace("http://www.w3.org/2002/07/owl#")
XSD = Namespace("http://www.w3.org/2001/XMLSchema#")
SKOS = Namespace("http://www.w3.org/2004/02/skos/core#")
SH = Namespace("http://www.w3.org/ns/shacl#")

PREFIXES = {
    "sg": str(SG),
    "owl": str(OWL),
    "rdfs": str(RDFS),
    "xsd": str(XSD),
    "skos": str(SKOS),
    "sh": str(SH),
}

PREFIX_BLOCK = "\n".join(f"PREFIX {p}: <{u}>" for p, u in PREFIXES.items())

GROUPS = {
    "role": "Роли и участники",
    "goal": "Цели и показатели",
    "process": "Бизнес-процессы и операции",
    "information": "Информационные объекты",
    "physical": "Физические объекты",
    "rule": "Бизнес-правила и ограничения",
    "system": "Система, модули, внешние системы",
}

GROUP_COLORS = {
    "role": "#4C78E8",
    "goal": "#E8A33D",
    "process": "#3FA66A",
    "information": "#9B6BD6",
    "physical": "#D95C5C",
    "rule": "#7A8A99",
    "system": "#20A4B8",
}

DEFAULT_KB_AUTHOR = os.environ.get("GAUSSURG_AUTHOR", "Недорезов П.И.")
