"""Document model for the AutoInfra technical references (content only, no layout)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple, Union

# Status labels used in tables and call-outs. They tell the reader (and the RAG metadata) how far
# a value can be trusted. Keep the wording stable: rag.chunker detects them.
PUBLISHED = "Published"          # stated in a cited public source (named in the row or section)
STANDARD = "ISO (secondary source)"  # ISO value as reproduced by several public secondary sources
FORMULA = "Textbook formula"     # standard engineering relation, see References
ILLUSTRATIVE = "Illustrative"    # AutoInfra example or site-policy suggestion, not a requirement
UNVERIFIED = "Unverified"        # not confirmed against the manufacturer; do not use as a specification
AUTOINFRA = "AutoInfra rule"     # rule implemented in AutoInfra's own code


@dataclass
class P:
    """A paragraph. ReportLab mini-markup (<b>, <i>, <sub>, <super>) is allowed."""
    text: str


@dataclass
class Bullets:
    items: Sequence[str]
    ordered: bool = False


@dataclass
class Table:
    header: Sequence[str]
    rows: Sequence[Sequence[str]]
    widths: Optional[Sequence[float]] = None   # fractions of the text width, summing to 1
    caption: Optional[str] = None


@dataclass
class Callout:
    """kind: warning | caution | note | unverified | illustrative"""
    kind: str
    title: str
    text: str


@dataclass
class Formula:
    lines: Sequence[str]
    where: Optional[str] = None


@dataclass
class Figure:
    """A diagram drawn by render.DIAGRAMS[name]; ``args`` are passed to it."""
    name: str
    caption: str
    args: dict = field(default_factory=dict)


Block = Union[P, Bullets, Table, Callout, Formula, Figure]


@dataclass
class Section:
    number: str
    title: str
    blocks: List[Block] = field(default_factory=list)
    subsections: List["Section"] = field(default_factory=list)


@dataclass
class Document:
    filename: str
    code: str
    title: str
    subtitle: str
    revision: str
    document_type: str
    equipment_type: str
    issued: str
    disclaimer: str              # printed on the cover and in section 1
    footer_note: str             # printed on every page
    sections: List[Section]
    glossary: List[Tuple[str, str]]
    references: List[str]
    keywords: str = ""


def S(number: str, title: str, *blocks: Block, sub: Sequence[Section] = ()) -> Section:
    """Shorthand used by the content modules."""
    return Section(number, title, list(blocks), list(sub))
