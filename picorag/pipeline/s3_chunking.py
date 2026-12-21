"""Step 3, chunking and metadata."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter

from picorag.pipeline.s1_loading import corpus_entries
from picorag.pipeline.s2_parsing import PROCESSED

CHUNKS = PROCESSED / "chunks.jsonl"
CHUNK_SIZE, CHUNK_OVERLAP = 1000, 150
TABLE_SIZE = 1500
LABEL_SIZE = 1500
NUMBERING = re.compile(r"^(Appendix )?([A-Z]|\d+)(\.\d+)*\.\s+")
SIZE_BINS = [250, 500, 750, 1000, 1500, 2000]
SPLITTER = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP,
                                          add_start_index=True)

Part = tuple[str, dict, dict]


def sections(pages: list[dict]) -> list[tuple[list[str], list[tuple[dict, dict]]]]:
    out = []
    for page in pages:
        for block in page["blocks"]:
            if block["type"] == "heading":
                continue
            if out and out[-1][0] == block["section"]:
                out[-1][1].append((block, page))
            else:
                out.append((block["section"], [(block, page)]))
    return out


def text_chunks(blocks: list[tuple[dict, dict]]) -> list[Part]:
    text, spans = "", []
    for block, page in blocks:
        if block["type"] in ("text", "list"):
            text += "\n\n" if text else ""
            spans.append((len(text), len(text) + len(block["text"]), page))
            text += block["text"]
    parts = []
    for piece in SPLITTER.create_documents([text]) if text else []:
        start = piece.metadata["start_index"]
        end = start + len(piece.page_content)
        pages = [page for s, e, page in spans if s < end and e > start]
        parts.append((piece.page_content, pages[0], pages[-1]))
    return parts


def table_parts(caption: str, markdown: str) -> list[str]:
    lines = markdown.split("\n")
    head, parts = lines[:2], [[]]

    def text(rows: list[str]) -> str:
        return "\n\n".join(x for x in (caption, "\n".join(head + rows)) if x)

    for row in lines[2:]:
        if parts[-1] and len(text(parts[-1] + [row])) > TABLE_SIZE:
            parts.append([])
        parts[-1].append(row)
    return [text(rows) for rows in parts]


def table_chunks(blocks: list[tuple[dict, dict]]) -> list[Part]:
    tables = []
    for block, page in blocks:
        if block["type"] != "table":
            continue
        if block.get("continued") and tables:
            tables[-1][1] += "\n\n" + block["text"]
            tables[-1][3] = page
        else:
            tables.append([block["caption"], block["text"], page, page])
    return [(part, first, last) for caption, markdown, first, last in tables
            for part in table_parts(caption, markdown)]


def citing_paragraph(caption: str, paragraphs: list[str]) -> str:
    number = re.match(r"Figure (\d+)\.", caption)
    if not number:
        return ""
    cites = re.compile(rf"\bFigure {number[1]}(?!\d)")
    return next((p for p in paragraphs if cites.search(p)), "")


def figure_chunks(blocks: list[tuple[dict, dict]], paragraphs: list[str]) -> list[Part]:
    figures = []
    for block, page in blocks:
        if block["type"] != "figure":
            continue
        if figures and figures[-1][0] == block["caption"] and figures[-1][2] is page:
            figures[-1][1] = figures[-1][1] + block["labels"]
        else:
            figures.append([block["caption"], block["labels"], page])
    parts = []
    for caption, labels, page in figures:
        kept, size = [], 0
        for row in labels:
            if size + len(row) > LABEL_SIZE:
                break
            kept.append(row)
            size += len(row) + 1
        text = [caption, citing_paragraph(caption, paragraphs)]
        if kept:
            text.append("Labels in the figure, row by row:\n" + "\n".join(kept))
        parts.append(("\n\n".join(x for x in text if x), page, page))
    return parts


def pages(chunk: dict) -> str:
    a, b = chunk["printed_page"], chunk["printed_page_end"]
    return f"p. {a}" if a == b else f"pp. {a}–{b}"


def heading(chunk: dict) -> str:
    path = [chunk["doc_title"].removeprefix("Raspberry Pi "),
            *(NUMBERING.sub("", title) for title in chunk["section_path"])]
    return f"{' > '.join(path)} ({pages(chunk)})"


def record(doc: dict, kind: str, section: list[str], part: Part, n: int) -> dict:
    text, first, last = part
    chunk = {
        "chunk_id": f"{doc['id']}::p{first['pdf_page']}::{n}",
        "type": kind,
        "doc_id": doc["id"], "board": doc["board"],
        "doc_title": doc["title"], "source_url": doc["source_url"],
        "section_path": section,
        "pdf_page": first["pdf_page"], "printed_page": first["printed_page"],
        "pdf_page_end": last["pdf_page"], "printed_page_end": last["printed_page"],
        "text": text,
    }
    return {**chunk, "embed_text": f"{heading(chunk)} | {text}"}


def chunk_document(doc: dict, pages: list[dict]) -> list[dict]:
    paragraphs = [b["text"] for p in pages for b in p["blocks"] if b["type"] in ("text", "list")]
    chunks, per_page = [], Counter()
    for section, blocks in sections(pages):
        for kind, parts in (("text", text_chunks(blocks)), ("table", table_chunks(blocks)),
                            ("figure", figure_chunks(blocks, paragraphs))):
            for part in parts:
                per_page[part[1]["pdf_page"]] += 1
                chunks.append(record(doc, kind, section, part, per_page[part[1]["pdf_page"]]))
    return chunks


def chunk_corpus(pages: list[dict]) -> list[dict]:
    kept = defaultdict(list)
    for page in pages:
        if not page["skip"]:
            kept[page["doc_id"]].append(page)
    return [c for doc in corpus_entries() for c in chunk_document(doc, kept[doc["id"]])]


def write_chunks(chunks: list[dict], path: Path = CHUNKS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks),
                    encoding="utf-8")


def read_chunks(path: Path = CHUNKS) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError("No chunks yet: run python scripts/download_corpus.py, "
                                "then python scripts/ingest.py")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def summary(chunks: list[dict]) -> str:
    docs = defaultdict(Counter)
    for c in chunks:
        docs[c["doc_id"]][c["type"]] += 1
    lines = [f"{doc_id:19} {sum(n.values()):>4} chunks: {n['text']:>3} text "
             f"{n['table']:>2} table {n['figure']:>3} figure" for doc_id, n in docs.items()]
    lines.append(f"\n{len(chunks)} chunks; characters of text per chunk:")
    for low, high in zip([0, *SIZE_BINS], [*SIZE_BINS, None]):
        n = sum(low <= len(c["text"]) and (high is None or len(c["text"]) < high) for c in chunks)
        span = f"{low:>5}-{high - 1}" if high else f"{low:>5}+"
        lines.append(f"  {span:<11} {'#' * -(-n // 2):<35} {n}")
    return "\n".join(lines)


def show(chunk: dict) -> str:
    lines = [f"{key:17} {' > '.join(value) if key == 'section_path' else value}"
             for key, value in chunk.items() if key not in ("text", "embed_text")]
    header = chunk["embed_text"].split(" | ", 1)[0]
    return "\n".join(lines) + f"\n{'embed header':17} {header}\n\n{chunk['text']}"


def main(argv: list[str]) -> None:
    chunks = read_chunks()
    if not argv:
        print(summary(chunks))
        return
    by_id = {c["chunk_id"]: c for c in chunks}
    missing = [i for i in argv if i not in by_id]
    if missing:
        sys.exit(f"No chunk {', '.join(missing)}.")
    print(f"\n\n{'-' * 72}\n".join(show(by_id[i]) for i in argv))


if __name__ == "__main__":
    main(sys.argv[1:])
