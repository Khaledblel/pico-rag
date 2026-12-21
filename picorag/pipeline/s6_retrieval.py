"""Step 6, retrieval: the best chunks for a question, for the right board."""
from __future__ import annotations

import argparse
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from picorag.config import Settings, load_settings, prompt
from picorag.pipeline import s4_embeddings
from picorag.pipeline.s3_chunking import read_chunks
from picorag.pipeline.s5_indexing import BM25Index, dense_search, open_index
from picorag.providers import rerank

BOARDS = ("pico", "pico_w", "pico2", "pico2_w")
SEARCH_K = 20
RRF_K = 60
RERANK_CANDIDATES = 10
HISTORY = 6
TURN_CHARS = 500

BOARD_NAME = re.compile(
    r"\bpico(?:[\s_-]?(2))?(?:[\s_-]?(w))?(?:[\s_-]?h)?\b|\brp(2040|2350)\b", re.I)
FAMILY = re.compile(r"\bpico[\s-]?(?:series|family|boards|range)\b"
                    r"|\b(?:famille|gamme|série|cartes)\s+(?:des\s+|de\s+)?(?:raspberry\s+pi\s+)?"
                    r"pico\b", re.I)
CHIPS = {"2040": ("pico", "pico_w"), "2350": ("pico2", "pico2_w")}

LLM = Callable[[str, str], str]


@dataclass
class Candidate:
    chunk: dict
    dense: float | None = None
    dense_rank: int | None = None
    bm25: float | None = None
    bm25_rank: int | None = None
    rrf: float = 0.0
    rrf_rank: int = 0
    rerank: float | None = None


@dataclass
class Retrieval:
    question: str
    query: str
    boards: list[str]
    candidates: list[Candidate]
    top_k: int
    gate_by: str
    best: float
    threshold: float
    times: dict[str, float]

    @property
    def passed(self) -> bool:
        return self.threshold <= 0 or self.best >= self.threshold

    @property
    def top(self) -> list[Candidate]:
        return self.candidates[:self.top_k]

    def gate(self) -> str:
        name = "MIN_SCORE" if self.gate_by == "reranker" else "MIN_DENSE_SCORE"
        if self.threshold <= 0:
            return f"off ({name} 0), best {self.gate_by} score {self.best:.2f}"
        return (f"best {self.gate_by} score {self.best:.2f} {'≥' if self.passed else '<'} "
                f"{name} {self.threshold:.2f}")

    def closest_sections(self, n: int = 3) -> list[dict]:
        seen, found = set(), []
        for c in self.candidates:
            key = (c.chunk["doc_id"], tuple(c.chunk["section_path"]))
            if key not in seen:
                seen.add(key)
                found.append(c.chunk)
        return found[:n]


def detect_boards(text: str) -> list[str]:
    named, chips = set(), set()
    for m in BOARD_NAME.finditer(FAMILY.sub(" ", text)):
        if m[3]:
            chips.update(CHIPS[m[3]])
        else:
            named.add("pico" + ("2" if m[1] else "") + ("_w" if m[2] else ""))
    found = named or chips
    return [] if len(found) == len(BOARDS) else [b for b in BOARDS if b in found]


def bm25_query(query: str) -> str:
    return BOARD_NAME.sub(" ", query)


def rewrite(question: str, history: Sequence[dict], llm: LLM | None) -> str:
    if not history or llm is None:
        return question
    turns = "\n".join(f"{m['role'].upper()}: {m['content'][:TURN_CHARS]}"
                      for m in history[-HISTORY:])
    standalone = llm(prompt("rewrite_v1"), f"CONVERSATION\n{turns}\n\nFOLLOW-UP\n{question}")
    return standalone.strip() or question


def fuse(dense: list[tuple[str, float]], lexical: list[tuple[str, float]],
         by_id: dict[str, dict]) -> list[Candidate]:
    found: dict[str, Candidate] = {}
    for rank, (chunk_id, score) in enumerate(dense, 1):
        found[chunk_id] = Candidate(by_id[chunk_id], dense=score, dense_rank=rank,
                                    rrf=1 / (RRF_K + rank))
    for rank, (chunk_id, score) in enumerate(lexical, 1):
        c = found.setdefault(chunk_id, Candidate(by_id[chunk_id]))
        c.bm25, c.bm25_rank = score, rank
        c.rrf += 1 / (RRF_K + rank)
    ranked = sorted(found.values(), key=lambda c: -c.rrf)
    for rank, c in enumerate(ranked, 1):
        c.rrf_rank = rank
    return ranked


class Retriever:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or load_settings()
        chunks = read_chunks()
        self.by_id = {c["chunk_id"]: c for c in chunks}
        self.collection = open_index(self.settings.embedding_model)
        self.bm25 = BM25Index(chunks)

    def retrieve(self, question: str, history: Sequence[dict] = (), board: str | None = None,
                 llm: LLM | None = None, **overrides) -> Retrieval:
        if board is not None and board not in BOARDS:
            raise ValueError(f"Unknown board {board!r}: one of {', '.join(BOARDS)}")
        if "embedding_model" in overrides:
            raise ValueError("The index holds one embedding model's vectors: build a new Retriever")
        s = replace(self.settings, **overrides)
        times: dict[str, float] = {}
        start = time.perf_counter()

        def lap(stage: str) -> None:
            nonlocal start
            now = time.perf_counter()
            times[stage], start = now - start, now

        query = rewrite(question, history, llm)
        lap("rewrite")
        boards = [board] if board else detect_boards(query)
        vector = s4_embeddings.embed([query], s.embedding_model)[0].tolist()
        lap("embed")
        dense = dense_search(self.collection, vector, SEARCH_K, boards)
        lap("dense")
        lexical = self.bm25.search(bm25_query(query), SEARCH_K, boards) if s.use_hybrid else []
        lap("bm25")
        candidates = fuse(dense, lexical, self.by_id)[:RERANK_CANDIDATES]
        lap("fusion")
        if s.use_rerank:
            scores = rerank.rerank(query, [c.chunk["embed_text"] for c in candidates],
                                   s.rerank_model)
            for c, score in zip(candidates, scores):
                c.rerank = score
            candidates.sort(key=lambda c: -c.rerank)
            lap("rerank")
            gate = ("reranker", candidates[0].rerank if candidates else 0.0, s.min_score)
        else:
            gate = ("dense", dense[0][1] if dense else 0.0, s.min_dense_score)
        return Retrieval(question, query, boards, candidates, s.top_k, *gate, times)


def show(r: Retrieval) -> None:
    print(f"Question: {r.question}")
    if r.query != r.question:
        print(f"Rewritten: {r.query}")
    print(f"Boards:   {', '.join(r.boards) or 'all four'}")
    print(f"Gate:     {'passed' if r.passed else 'stopped'}, {r.gate()}\n")
    print(f"{'#':>2}  {'chunk':28} {'type':6} {'pages':9} {'dense (rank)':>13} "
          f"{'BM25 (rank)':>12} {'RRF':>4} {'rerank':>7}")
    for i, c in enumerate(r.candidates, 1):
        ch = c.chunk
        pages = (f"p. {ch['printed_page']}" if ch["printed_page_end"] == ch["printed_page"]
                 else f"pp. {ch['printed_page']}–{ch['printed_page_end']}")
        dense = f"{c.dense:.3f} ({c.dense_rank})" if c.dense is not None else "-"
        bm25 = f"{c.bm25:.1f} ({c.bm25_rank})" if c.bm25 is not None else "-"
        score = f"{c.rerank:.3f}" if c.rerank is not None else "-"
        print(f"{i:>2}{'*' if i <= r.top_k else ' '} {ch['chunk_id']:28} {ch['type']:6} "
              f"{pages:9} {dense:>13} {bm25:>12} {c.rrf_rank:>4} {score:>7}")
    print(f"\n* in the prompt (TOP_K {r.top_k}). Time: "
          + " · ".join(f"{stage} {t:.2f} s" for stage, t in r.times.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 6 for one question.")
    parser.add_argument("question")
    parser.add_argument("--board", choices=BOARDS,
                        help="as the board selector does; default: the boards the question names")
    parser.add_argument("--no-hybrid", action="store_true", help="dense search only")
    parser.add_argument("--no-rerank", action="store_true", help="without the reranker")
    args = parser.parse_args()
    retriever = Retriever()
    overrides = {}
    if args.no_hybrid:
        overrides["use_hybrid"] = False
    if args.no_rerank:
        overrides["use_rerank"] = False
    show(retriever.retrieve(args.question, board=args.board, **overrides))


if __name__ == "__main__":
    main()
