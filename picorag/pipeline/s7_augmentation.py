"""Step 7, context augmentation: the chat messages for the answer."""
from __future__ import annotations

import functools
import json
from dataclasses import dataclass

from picorag.config import prompt
from picorag.diagrams.board import PINOUT_SOURCE
from picorag.pipeline.s3_chunking import heading, read_chunks

PROMPT = "answer_v1"
SOURCE_CHARS = 12_000
LANGUAGES = {"en": "English", "fr": "French"}


@dataclass
class Source:
    id: str
    chunk: dict


@functools.cache
def pinouts() -> dict[str, dict]:
    chunks = read_chunks()
    return {board: next(c for c in chunks if c["doc_id"] == doc_id and c["type"] == "figure"
                        and c["pdf_page"] == page)
            for board, (doc_id, page) in PINOUT_SOURCE.items()}


def with_pinout(chunks: list[dict], boards: list[str]) -> list[dict]:
    pinout = pinouts()[(boards or ["pico"])[0]]
    return chunks if pinout in chunks else [*chunks, pinout]


def number_sources(chunks: list[dict], budget: int = SOURCE_CHARS) -> list[Source]:
    sources, used = [], 0
    for chunk in chunks:
        used += len(chunk["text"])
        if sources and used > budget:
            break
        sources.append(Source(f"S{len(sources) + 1}", chunk))
    return sources


def user_message(question: str, sources: list[Source], previous_spec: dict | None,
                 language: str | None = None) -> str:
    blocks = "\n\n".join(f"[{s.id}] {heading(s.chunk)} [board: {s.chunk['board']}]\n"
                         f"{s.chunk['text']}" for s in sources)
    previous = json.dumps(previous_spec, ensure_ascii=False) if previous_spec else "null"
    text = f"SOURCES\n{blocks}\n\nPREVIOUS DIAGRAM\n{previous}\n\nQUESTION\n{question}"
    if language:
        text += f"\n\nANSWER LANGUAGE\n{LANGUAGES[language]}"
    return text


def messages(question: str, sources: list[Source], previous_spec: dict | None,
             language: str | None = None) -> list[dict]:
    return [{"role": "system", "content": prompt(PROMPT)},
            {"role": "user", "content": user_message(question, sources, previous_spec, language)}]
