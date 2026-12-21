"""Step 2, parsing and preprocessing."""
from __future__ import annotations

import functools
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from docling_core.types.doc import DoclingDocument

from picorag.pipeline.s1_loading import ROOT, Document, load_corpus

PROCESSED = ROOT / "data" / "processed"
CACHE = PROCESSED / "docling"
PAGES = PROCESSED / "pages.jsonl"

ADMONITIONS = {"Note", "Tip", "Important", "Caution", "Warning"}
SKIP_SECTIONS = ("Documentation Release History",)
CAPTION = re.compile(r"(Figure|Table) \d+\.")
INDENT = 10
TERM_CHARS = 60
CHARS = {0xFE0E: None, 0xFE0F: None, 0x200B: None, 0x2060: None, 0xFEFF: None, 0xAD: None,
         0xFB00: "ff", 0xFB01: "fi", 0xFB02: "fl", 0xFB03: "ffi", 0xFB04: "ffl",
         0xFB05: "st", 0xFB06: "st"}
LABEL_CHARS = set("°±×Ωμµ")
OCR_FIXES = [
    (re.compile(r"\b(GP|GPIO|UART|SPI|I2C|ADC)([0-9O]*O[0-9O]*)\b"),
     lambda m: m[1] + m[2].replace("O", "0")),
    (re.compile(r"\b12C(?=[01]\b)"), "I2C"),
    (re.compile(r"\bGPI0(?=\d)"), "GPIO")]


def clean(text: str) -> str:
    text = " ".join(text.translate(CHARS).split())
    text = re.sub(r"(?<=[\w)]) (?=[,.;:)]+(\s|$))", "", text)
    text = re.sub(r"\( (?=\w)", "(", text)
    return re.sub(r"(?<=\w)/ (?=\w)", "/", text)


def clean_label(text: str) -> str:
    text = clean("".join(c for c in text if c.isascii() or c in LABEL_CHARS))
    for pattern, repl in OCR_FIXES:
        text = pattern.sub(repl, text)
    return text if re.search(r"[A-Za-z]{2}|\d", text) else ""


@functools.cache
def converter():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(do_ocr=True, ocr_options=RapidOcrOptions(scale=6))
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def docling_document(doc: Document, refresh: bool = False) -> DoclingDocument:
    path = CACHE / f"{doc.doc_id}.json"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        converter().convert(doc.file).document.save_as_json(path, ensure_ascii=False)
    dl = DoclingDocument.load_from_json(path)
    digest = hashlib.sha256(doc.file.read_bytes()).hexdigest()
    if dl.origin.binary_hash != int(digest[-16:], 16):
        raise RuntimeError(f"{path.relative_to(ROOT)} comes from another version of "
                           f"{doc.file.name}: run python scripts/ingest.py --refresh")
    return dl


@dataclass
class Item:
    kind: str
    text: str
    left: float
    top: float
    bottom: float
    node: object


def page_items(dl: DoclingDocument, heights: dict[int, float]) -> dict[int, list[Item]]:
    pages = defaultdict(list)
    for node, _ in dl.iterate_items():
        if node.parent and node.parent.cref.startswith(("#/pictures", "#/tables")):
            continue
        text = getattr(node, "text", "")
        for prov in node.prov:
            box = prov.bbox.to_top_left_origin(heights[prov.page_no])
            part = text[prov.charspan[0]:prov.charspan[1]] if len(node.prov) > 1 else text
            pages[prov.page_no].append(
                Item(node.label.value, clean(part), box.l, box.t, box.b, node))
    for items in pages.values():
        items.sort(key=lambda it: it.top)
    return pages


def outline(pdf: Path) -> dict[tuple[int, str], int]:
    with pymupdf.open(pdf) as f:
        return {(page, clean(title).lower()): level for level, title, page in f.get_toc()}


def figure_labels(node, dl: DoclingDocument, height: float) -> list[str]:
    captions = {c.cref for c in node.captions}
    boxes = []
    for ref in node.children:
        child = ref.resolve(dl)
        label = "" if ref.cref in captions else clean_label(getattr(child, "text", ""))
        if label:
            b = child.prov[0].bbox.to_top_left_origin(height)
            boxes.append(((b.t + b.b) / 2, b.b - b.t, b.l, label))
    if not boxes:
        return []
    line = statistics.median(b[1] for b in boxes)
    rows = []
    for centre, size, left, label in sorted(b for b in boxes if b[1] <= 2 * line):
        if rows and centre - rows[-1][0] < line / 2:
            rows[-1][1].append((left, label))
        else:
            rows.append([centre, [(left, label)]])
    tall = [label for _, size, _, label in sorted(boxes) if size > 2 * line]
    return [" · ".join(label for _, label in sorted(row)) for _, row in rows] + tall


def table_markdown(node) -> str:
    grid = [[clean(c.text).replace("|", r"\|") for c in row] for row in node.data.grid]
    flags = [[c.column_header for c in row] for row in node.data.grid]
    if not grid:
        return ""
    n = 0
    while (n < len(grid) - 1 and any(flags[n])
           and all(f for text, f in zip(grid[n], flags[n]) if text)):
        n += 1
    n = max(n, 1)
    header = []
    for j in range(len(grid[0])):
        parts = []
        for row in grid[:n]:
            if row[j] and row[j] not in parts:
                parts.append(row[j])
        header.append(" / ".join(parts))
    body = grid[n:]
    for above, row in zip(body, body[1:]):
        row[0] = row[0] or above[0]
    rows = [header, ["---"] * len(header), *body]
    return "\n".join("| " + " | ".join(row) + " |" for row in rows)


def list_markdown(items: list[Item]) -> str:
    left = min(it.left for it in items)
    return "\n".join(("  " if it.left > left + INDENT else "")
                     + (it.node.marker if it.node.enumerated else "-") + " " + it.text
                     for it in items)


def is_term(it: Item, nxt: Item | None) -> bool:
    return (nxt is not None and {it.kind, nxt.kind} <= {"text", "section_header"}
            and len(it.text) <= TERM_CHARS and nxt.left >= it.left + INDENT
            and nxt.top - it.bottom < 12)


def page_blocks(items: list[Item], page_no: int, headings: dict, dl: DoclingDocument,
                height: float) -> list[dict]:
    blocks, caption, i = [], "", 0
    while i < len(items):
        it, nxt = items[i], items[i + 1] if i + 1 < len(items) else None
        i += 1
        if it.kind in ("picture", "table", "document_index"):
            own = clean(" ".join(c.resolve(dl).text for c in it.node.captions))
            if caption and not CAPTION.match(own):
                own = f"{caption} {own}".strip()
            caption = ""
            if it.kind == "picture":
                labels = figure_labels(it.node, dl, height)
                if not own and blocks and blocks[-1]["type"] == "figure":
                    own = blocks[-1]["caption"]
                if own or labels:
                    blocks.append({"type": "figure", "caption": own, "labels": labels})
            else:
                blocks.append({"type": "table", "caption": own, "text": table_markdown(it.node)})
        elif not it.text or it.text.isdecimal():
            continue
        elif it.kind in ("section_header", "text") and (
                level := headings.pop((page_no, it.text.lower().removeprefix("appendix ")), None)):
            blocks.append({"type": "heading", "level": level, "text": it.text})
        elif it.kind == "list_item":
            run = [it]
            while i < len(items) and items[i].kind == "list_item":
                run.append(items[i])
                i += 1
            blocks.append({"type": "list", "text": list_markdown(run)})
        elif CAPTION.fullmatch(it.text):
            caption = it.text
            if nxt and nxt.kind in ("text", "caption") and nxt.text:
                caption += " " + nxt.text
                i += 1
        elif it.kind == "caption" or (CAPTION.match(it.text) and nxt
                                      and nxt.kind in ("picture", "table")):
            caption = it.text
        elif it.text in ADMONITIONS and nxt and nxt.kind == "text":
            blocks.append({"type": "text", "text": f"{it.text}: {nxt.text}"})
            i += 1
        elif is_term(it, nxt):
            lines = [f"- {it.text}: {nxt.text}"]
            i += 1
            while i + 1 < len(items) and is_term(items[i], items[i + 1]):
                lines.append(f"- {items[i].text}: {items[i + 1].text}")
                i += 2
            blocks.append({"type": "list", "text": "\n".join(lines)})
        else:
            blocks.append({"type": "text", "text": it.text})
    if caption:
        blocks.append({"type": "text", "text": caption})
    return blocks


def continues_table(blocks: list[dict], previous: list[dict]) -> None:
    if blocks and previous and blocks[0]["type"] == previous[-1]["type"] == "table":
        blocks[0]["continued"] = True
        blocks[0]["caption"] = blocks[0]["caption"] or previous[-1]["caption"]


def to_markdown(blocks: list[dict]) -> str:
    out = []
    for b in blocks:
        if b["type"] == "heading":
            out.append("#" * b["level"] + " " + b["text"])
        elif b["type"] == "figure":
            labels = [f"> {row}" for row in b["labels"]]
            out.append("\n".join([b["caption"] or "(figure)", *labels]))
        elif b["type"] == "table":
            out.append("\n\n".join(x for x in (b["caption"], b["text"]) if x))
        else:
            out.append(b["text"])
    return "\n\n".join(out)


def parse_document(doc: Document, dl: DoclingDocument) -> list[dict]:
    headings = outline(doc.file)
    first = min(page for page, _ in headings)
    items = page_items(dl, {p.pdf_page: p.height for p in doc.pages})
    path, records, previous = [], [], []
    for page in doc.pages:
        blocks = page_blocks(items.get(page.pdf_page, []), page.pdf_page, headings, dl,
                             page.height)
        continues_table(blocks, previous)
        for b in blocks:
            if b["type"] == "heading":
                path = [h for h in path if h[0] < b["level"]] + [(b["level"], b["text"])]
            b["section"] = [title for _, title in path]
        history = bool(blocks) and all(
            b["section"] and b["section"][0].endswith(SKIP_SECTIONS) for b in blocks)
        records.append({
            "doc_id": doc.doc_id, "board": doc.board,
            "pdf_page": page.pdf_page, "printed_page": page.printed_page,
            "skip": page.pdf_page < first or page.printed_page is None or history,
            "markdown": to_markdown(blocks),
            "blocks": blocks,
        })
        previous = blocks
    if headings:
        raise RuntimeError(f"{doc.doc_id}: outline entries not found on their page: "
                           + ", ".join(f"{t!r} (p. {p})" for p, t in headings))
    return records


def parse_corpus(refresh: bool = False) -> list[dict]:
    return [record for doc in load_corpus()
            for record in parse_document(doc, docling_document(doc, refresh))]


def write_pages(records: list[dict], path: Path = PAGES) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
                    encoding="utf-8")


def summary(records: list[dict]) -> str:
    docs = defaultdict(list)
    for r in records:
        docs[r["doc_id"]].append(r)
    lines = []
    for doc_id, pages in docs.items():
        kept = [p for p in pages if not p["skip"]]
        count = Counter(b["type"] for p in kept for b in p["blocks"])
        chars = sum(len(p["markdown"]) for p in kept)
        lines.append(f"{doc_id:19} {len(pages):>3} pages ({len(pages) - len(kept)} skipped) "
                     f"{count['heading']:>3} headings {count['table']:>2} tables "
                     f"{count['figure']:>3} figures {chars:>8,} chars")
    return "\n".join(lines)
