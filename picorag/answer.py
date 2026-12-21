"""PicoRAG's answer to a question."""
from __future__ import annotations

import argparse
import functools
import json
import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from picorag.config import Settings, load_settings
from picorag.diagrams.views import Rendered, ViewPlan, plan_views, render_views
from picorag.pipeline import s4_embeddings
from picorag.pipeline.s3_chunking import heading
from picorag.pipeline.s6_retrieval import BOARDS, Retrieval, Retriever
from picorag.pipeline.s7_augmentation import Source, messages, number_sources, with_pinout
from picorag.pipeline.s8_generation import Generation, generate, spec_errors
from picorag.providers import rerank
from picorag.providers.llm import AzureLLM, LLMError

log = logging.getLogger(__name__)

MESSAGES = {
    "insufficient": {
        "en": "I can't find this in the Pico datasheets.",
        "fr": "Je ne trouve pas cette information dans les fiches techniques de la Pico."},
    "out_of_scope": {
        "en": "I only answer questions about the Raspberry Pi Pico, Pico W, Pico 2 and Pico 2 W.",
        "fr": "Je réponds uniquement aux questions sur les Raspberry Pi Pico, Pico W, Pico 2 "
              "et Pico 2 W."},
}
DRAWINGS = 32
ACCENT = re.compile(r"[àâçéèêëîïôùûœ]", re.I)
CAPTION = re.compile(r"(?:Figure|Table) \d+")
FRENCH_WORD = re.compile(r"\b(?:le|la|les|un|une|des|du|est|et|se|quel|quelle|quels|quelles|"
                         r"comment|combien|pourquoi|quoi|faut|peut|peuvent|sur|avec|pour|dans|"
                         r"je|qu|broches?|carte)\b", re.I)


def detect_language(text: str) -> str:
    return "fr" if ACCENT.search(text) or len(FRENCH_WORD.findall(text)) >= 2 else "en"


@dataclass
class SourceRef:
    id: str
    heading: str
    url: str
    board: str
    chunk_id: str
    label: str = ""


def source_ref(chunk: dict, source_id: str = "") -> SourceRef:
    caption = CAPTION.match(chunk["text"]) if chunk["type"] != "text" else None
    return SourceRef(source_id, heading(chunk), f"{chunk['source_url']}#page={chunk['pdf_page']}",
                     chunk["board"], chunk["chunk_id"], caption[0] if caption else "")


@dataclass
class AnswerResult:
    question: str
    language: str = "en"
    status: str = ""
    answer: str = ""
    sources: list[SourceRef] = field(default_factory=list)
    sent: list[SourceRef] = field(default_factory=list)
    diagram: dict | None = None
    retrieval: Retrieval | None = None
    prompt: list[dict] = field(default_factory=list)
    generation: Generation | None = None
    gate: str = ""
    views: ViewPlan = field(default_factory=lambda: ViewPlan([], [], None))
    drawings: list[Rendered] = field(default_factory=list)
    model: str = ""
    times: dict[str, float] = field(default_factory=dict)

    @property
    def spec(self) -> dict | None:
        return self.views.spec if self.views.views else None


@functools.lru_cache(maxsize=DRAWINGS)
def _render(spec: str, views: tuple[str, ...]) -> tuple[list[str], list[str], list[Rendered]]:
    plan = ViewPlan(list(views), list(views), json.loads(spec))
    drawings = render_views(plan)
    return plan.views, plan.notes, drawings


def draw(plan: ViewPlan) -> list[Rendered]:
    if not plan.views:
        return []
    views, notes, drawings = _render(json.dumps(plan.spec, sort_keys=True), tuple(plan.views))
    plan.views, plan.notes = list(views), plan.notes + notes
    return list(drawings)


class Assistant:
    def __init__(self, settings: Settings | None = None, retriever: Retriever | None = None,
                 llm: AzureLLM | None = None):
        self.settings = settings or load_settings()
        self.retriever = retriever or Retriever(self.settings)
        self.llm, self.llm_error = llm, ""
        if llm is None:
            try:
                self.llm = AzureLLM(self.settings)
            except LLMError as exc:
                self.llm_error = str(exc)

    def warm_up(self) -> None:
        s4_embeddings.embed(["warm up"], self.settings.embedding_model)
        rerank.rerank("warm up", ["warm up"], self.settings.rerank_model)

    def answer(self, question: str, history: Sequence[dict] = (), previous_spec: dict | None = None,
               board: str | None = None, language: str | None = None,
               on_step: Callable[[str], object] | None = None, **overrides) -> AnswerResult:
        start = time.perf_counter()
        result = AnswerResult(question, language or detect_language(question))
        self._answer(result, history, previous_spec, board, language, on_step or (lambda s: None),
                     overrides)
        result.times["total"] = time.perf_counter() - start
        return result

    def _answer(self, result: AnswerResult, history, previous_spec, board, language, step,
                overrides) -> None:
        step("search")
        start = time.perf_counter()
        rewriter = self._rewrite if self.llm else None
        r = result.retrieval = self.retriever.retrieve(result.question, history, board, rewriter,
                                                       **overrides)
        result.times["retrieval"] = time.perf_counter() - start
        if not r.passed:
            self._decline(result, "insufficient", "retrieval")
            return
        if self.llm is None:
            self._error(result, self.llm_error)
            return
        step("write")
        sources = self._sources(r)
        result.sent = [source_ref(s.chunk, s.id) for s in sources]
        result.prompt = messages(r.query, sources, previous_spec, language)
        try:
            g = result.generation = generate(result.prompt, {s.id for s in sources}, self.llm)
        except LLMError as exc:
            self._error(result, str(exc))
            return
        result.model = self.llm.model
        result.times["generation"] = sum(g.times.values())
        if g.result["status"] == "answered":
            chunks = {s.id: s.chunk for s in sources}
            result.status, result.answer = "answered", g.result["answer"]
            cited = sorted(g.result["citations"], key=lambda i: int(i[1:]))
            result.sources = [source_ref(chunks[i], i) for i in cited]
            result.diagram = g.result["diagram"]
            if board and result.diagram and result.diagram.get("spec"):
                result.diagram["spec"]["board"] = board
        else:
            self._decline(result, g.result["status"], g.gate)
        step("draw")
        start = time.perf_counter()
        result.views = plan_views(g.result)
        result.drawings = draw(result.views)
        result.times["drawing"] = time.perf_counter() - start
        log.info("views %s", json.dumps({"question": result.question, "asked": result.views.asked,
                                         "shown": result.views.views,
                                         "notes": result.views.notes}, ensure_ascii=False))

    @staticmethod
    def _sources(r: Retrieval) -> list[Source]:
        return number_sources(with_pinout([c.chunk for c in r.top], r.boards))

    def _rewrite(self, system: str, user: str) -> str:
        try:
            return self.llm.complete(system, user)
        except LLMError:
            return ""

    def _decline(self, result: AnswerResult, status: str, gate: str) -> None:
        result.status, result.gate = status, gate
        result.answer = MESSAGES[status][result.language]
        if status == "insufficient":
            result.sources = [source_ref(c) for c in result.retrieval.closest_sections()]

    @staticmethod
    def _error(result: AnswerResult, message: str) -> None:
        result.status, result.answer = "error", message


def show(result: AnswerResult, debug: bool = False) -> None:
    r = result.retrieval
    print(f"\nQ: {result.question}")
    if r and r.query != result.question:
        print(f"   searched as: {r.query}")
    print(f"Status: {result.status}" + (f" (gate: {result.gate})" if result.gate else ""))
    print(result.answer)
    if result.sources:
        print("Sources:" if result.status == "answered" else "Closest sections:")
        for s in result.sources:
            print(f"  {f'[{s.id}] ' if s.id else ''}{s.heading}  {s.url}")
    plan, g = result.views, result.generation
    if result.status == "answered" or plan.asked:
        asked, shown = ", ".join(plan.asked) or "none", ", ".join(plan.views) or "none"
        print(f"Views asked: {asked}; shown: {shown}" + (f". Why: {plan.why}" if plan.why else ""))
        for note in plan.notes:
            print(f"  Note: {note}")
        if result.status == "answered" and plan.asked:
            if g.repaired is None:
                state = "valid"
            elif g.repaired:
                state = f"valid after the repair call (first error: {g.spec_errors[0]})"
            else:
                state = f"still invalid after the repair call ({spec_errors(g.result)[0]})"
            print(f"Spec: {state}")
    times = " · ".join(f"{step} {t:.1f} s" for step, t in result.times.items())
    print(f"Time: {times}" + (f" (reranker {r.times['rerank']:.1f} s)" if r and "rerank" in r.times
                              else "") + (f" · {result.model}" if result.model else ""))
    if debug:
        for m in result.prompt:
            print(f"\n--- {m['role']}\n{m['content']}")
        for reply in g.replies if g else []:
            print(f"\n--- reply\n{reply}")


def save(result: AnswerResult, folder: Path, n: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for d in result.drawings:
        (folder / f"{n}_{d.view}.svg").write_bytes(d.svg)
        (folder / f"{n}_{d.view}.png").write_bytes(d.png)
    if result.drawings:
        print(f"Saved: {', '.join(f'{n}_{d.view}.svg|png' for d in result.drawings)} in {folder}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Answer questions, as one conversation.")
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--board", choices=BOARDS, help="as the board selector does")
    parser.add_argument("--save", type=Path, metavar="DIR", help="save the drawings in DIR")
    parser.add_argument("--debug", action="store_true",
                        help="print the prompt and the model's raw JSON")
    args = parser.parse_args()
    try:
        assistant = Assistant()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    history, spec = [], None
    for n, question in enumerate(args.questions, 1):
        result = assistant.answer(question, history, spec, args.board)
        show(result, args.debug)
        if args.save:
            save(result, args.save, n)
        history += [{"role": "user", "content": question},
                    {"role": "assistant", "content": result.answer}]
        spec = result.spec or spec


if __name__ == "__main__":
    main()
