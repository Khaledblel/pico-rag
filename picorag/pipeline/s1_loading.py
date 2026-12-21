"""Step 1, loading: open each PDF listed in corpus/corpus.yaml with PyMuPDF."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
import yaml

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "corpus" / "corpus.yaml"
FOOTER_PT = 60


@dataclass
class Page:
    doc_id: str
    board: str
    pdf_page: int
    printed_page: int | None
    text: str
    width: float
    height: float


@dataclass
class Document:
    doc_id: str
    board: str
    title: str
    source_url: str
    file: Path
    pages: list[Page] = field(default_factory=list)


def printed_number(page: pymupdf.Page) -> int | None:
    bottom = page.rect.height - FOOTER_PT
    lines = [s.strip() for b in page.get_text("blocks") if b[1] > bottom
             for s in b[4].splitlines()]
    numbers = [int(s) for s in lines if s.isdecimal()]
    return numbers[-1] if numbers else None


def load_document(entry: dict) -> Document:
    doc = Document(entry["id"], entry["board"], entry["title"], entry["source_url"],
                   ROOT / entry["file"])
    with pymupdf.open(doc.file) as pdf:
        for page in pdf:
            doc.pages.append(Page(doc.doc_id, doc.board, page.number + 1, printed_number(page),
                                  page.get_text(), page.rect.width, page.rect.height))
    return doc


def corpus_entries(path: Path = CORPUS) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["documents"]


def load_corpus(path: Path = CORPUS) -> list[Document]:
    return [load_document(e) for e in corpus_entries(path)]
