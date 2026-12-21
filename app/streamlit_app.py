"""PicoRAG's chat app."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from picorag.answer import Assistant, AnswerResult  # noqa: E402
from picorag.pipeline.s3_chunking import pages  # noqa: E402

BOARDS = {"Auto": None, "Pico": "pico", "Pico W": "pico_w", "Pico 2": "pico2",
          "Pico 2 W": "pico2_w"}
BOARD_NAMES = {v: k for k, v in BOARDS.items() if v}
LANGUAGES = {"Auto": None, "English": "en", "Français": "fr"}
VIEWS = {"board": "Board", "schematic": "Schematic", "breadboard": "Breadboard"}
STATUS = {
    "answered": ("Answered", ":material/check_circle:", "green"),
    "insufficient": ("Not in the datasheets", ":material/search_off:", "orange"),
    "out_of_scope": ("Out of scope", ":material/block:", "gray"),
    "error": ("Error", ":material/error:", "red"),
}
AVATARS = {"user": ":material/person:", "assistant": ":material/memory:"}
EXAMPLES = [
    "Where is GP28 on the Pico 2 W?",
    "Quelles broches peuvent lire une tension analogique\u00a0?",
    "How do I connect a push button to GP14 using the internal pull-up?",
    "Show me how to plug an LED into GP15 on a breadboard.",
    "I have a Pico 2 W, an LED, a button and a 10k pot. Which pins should I use, "
    "and how do I build it?",
    "What is the maximum clock speed of the Pico 2?",
]
PROMPTS = "answer_v1, repair_v1, rewrite_v1"
FOOTER = "Answers come from Raspberry Pi's datasheets. Check your wiring before powering the board."
CITATION = re.compile(r"\[(S\d+)\]")


@st.cache_resource(show_spinner="Loading the datasheet index and the search models "
                                "(the first start downloads about 2 GB)...")
def load_assistant() -> Assistant:
    assistant = Assistant()
    assistant.warm_up()
    return assistant


def escape(text: str) -> str:
    return text.replace("$", "\\$")


def conversation_markdown(messages: list[dict]) -> str:
    lines = ["# PicoRAG conversation", ""]
    for m in messages:
        if m["role"] == "user":
            lines += [f"**You:** {m['content']}", ""]
            continue
        r: AnswerResult = m["result"]
        lines += [f"**PicoRAG** ({STATUS[r.status][0].lower()}):", "", r.answer, ""]
        if r.sources:
            lines.append("Sources:" if r.status == "answered" else "Closest sections:")
            lines += [f"- {f'[{s.id}] ' if s.id else ''}{s.heading}: {s.url}" for s in r.sources]
            lines.append("")
        if r.views.views:
            lines += [f"Views: {', '.join(r.views.views)}", ""]
    return "\n".join([*lines, f"*{FOOTER}*", ""])


def clear() -> None:
    st.session_state.messages, st.session_state.spec = [], None


def ask_example(question: str) -> None:
    st.session_state.pending = question


def show_sources(result: AnswerResult) -> None:
    title = "Sources" if result.status == "answered" else "Closest sections"
    with st.expander(f"{title} ({len(result.sources)})", icon=":material/menu_book:"):
        for s in result.sources:
            path, where = s.heading.rsplit(" (", 1)
            parts = [path.replace(" > ", " › "), s.label, where.rstrip(")")]
            badge = f":gray-badge[{s.id}] " if s.id else ""
            st.markdown(f"{badge}{' · '.join(p for p in parts if p)} · [open the page]({s.url})")


def show_drawings(result: AnswerResult, n: int) -> None:
    tabs = st.tabs([VIEWS[d.view] for d in result.drawings])
    for tab, d in zip(tabs, result.drawings):
        with tab:
            st.image(d.svg.decode("utf-8"),
                     width="stretch" if d.view == "breadboard" else "content")
            row = st.container(horizontal=True)
            row.download_button("SVG", d.svg, f"picorag_{n}_{d.view}.svg", "image/svg+xml",
                                key=f"svg-{n}-{d.view}", icon=":material/download:",
                                on_click="ignore")
            row.download_button("PNG", lambda d=d: d.png, f"picorag_{n}_{d.view}.png",
                                "image/png", key=f"png-{n}-{d.view}", icon=":material/download:",
                                on_click="ignore")


def show_diagnostics(result: AnswerResult) -> None:
    r, g, plan = result.retrieval, result.generation, result.views
    with st.expander("Diagnostics", icon=":material/troubleshoot:"):
        retrieval, prompt, reply, views, times = st.tabs(
            ["Retrieval", "Prompt", "Model reply", "Views", "Time"])
        with retrieval:
            if r is None:
                st.caption("No retrieval.")
            else:
                boards = ", ".join(BOARD_NAMES[b] for b in r.boards) or "all four boards"
                declined = {"retrieval": "stopped here", "model": "declined by the model",
                            "citations": "no valid citation"}.get(result.gate, "passed")
                st.markdown(f"**Searched as:** {escape(r.query)}  \n**Board filter:** {boards}  \n"
                            f"**Gate 1:** {r.gate()}  \n**Gates 2 and 3 (model, citations):** "
                            f"{declined if r.passed else 'not reached'}")
                sent = {s.chunk_id: s.id for s in result.sent}
                rows = [{"#": i, "chunk": c.chunk["chunk_id"], "type": c.chunk["type"],
                         "pages": pages(c.chunk), "dense": c.dense, "BM25": c.bm25,
                         "RRF rank": c.rrf_rank, "rerank": c.rerank,
                         "in prompt": sent.pop(c.chunk["chunk_id"], "")}
                        for i, c in enumerate(r.candidates, 1)]
                rows += [{"#": None, "chunk": chunk_id, "type": "figure", "pages": "",
                          "in prompt": f"{source_id} (pinout)"}
                         for chunk_id, source_id in sent.items()]
                small = {k: st.column_config.Column(width="small") for k in rows[0]}
                st.dataframe(rows, hide_index=True, column_config={
                    **small, "chunk": st.column_config.Column(width=180),
                    **{k: st.column_config.NumberColumn(format="%.3f", width="small")
                       for k in ("dense", "BM25", "rerank")}})
        with prompt:
            st.caption(f"Prompt versions: {PROMPTS}")
            for m in result.prompt:
                st.markdown(f"**{m['role']}**")
                st.code(m["content"], language=None, wrap_lines=True, height=260)
            if not result.prompt:
                st.caption("No prompt: the model wasn't called.")
        with reply:
            st.markdown(f"**Provider:** Azure OpenAI  \n**Model:** {result.model or 'not called'}")
            for label, raw in zip(["Answer", "Repair"], g.replies if g else []):
                st.markdown(f"**{label}**")
                st.json(json.loads(raw), expanded=2)
            if g and g.spec_errors:
                st.markdown("**Spec errors sent to the repair call:**  \n"
                            + "  \n".join(f"- {e}" for e in g.spec_errors))
        with views:
            st.markdown(f"**Asked by the model:** {', '.join(plan.asked) or 'none'}  \n"
                        f"**Shown:** {', '.join(plan.views) or 'none'}  \n"
                        f"**Why:** {plan.why or '-'}")
            for note in plan.notes:
                st.caption(note)
            if plan.spec:
                st.json(plan.spec, expanded=False)
        with times:
            parts = {"retrieval": r.times if r else {}, "generation": g.times if g else {}}
            rows = []
            for step, seconds in result.times.items():
                rows.append({"step": step, "seconds": round(seconds, 2)})
                rows += [{"step": f"· {k}", "seconds": round(v, 2)}
                         for k, v in parts.get(step, {}).items()]
            st.dataframe(rows, hide_index=True)


def show_answer(result: AnswerResult, n: int, diagnostics: bool) -> None:
    label, icon, color = STATUS[result.status]
    st.badge(label, icon=icon, color=color)
    if result.status == "error":
        st.error(result.answer)
    else:
        st.markdown(CITATION.sub(r":gray-badge[\1]", escape(result.answer)))
    if result.sources:
        show_sources(result)
    if result.drawings:
        show_drawings(result, n)
    for note in result.views.notes:
        st.caption(f":material/info: {note}")
    if diagnostics:
        show_diagnostics(result)


st.set_page_config(page_title="PicoRAG", page_icon=":material/memory:")
st.html("<style>"
        "[data-testid='stMainBlockContainer'], [data-testid='stBottomBlockContainer'] "
        "{max-width: 960px} "
        "[data-testid='stImage'] img {background: #fff; border-radius: 6px}</style>")
st.session_state.setdefault("messages", [])
st.session_state.setdefault("spec", None)

try:
    assistant = load_assistant()
except RuntimeError as exc:
    st.error(str(exc))
    st.stop()
settings = assistant.settings

with st.sidebar:
    st.header("Settings")
    if assistant.llm:
        st.caption(f":material/cloud: Azure OpenAI · `{assistant.llm.deployment}`")
    else:
        st.warning(assistant.llm_error, icon=":material/key_off:")
    board = BOARDS[st.selectbox(
        "Board", list(BOARDS),
        help="Filters the search and sets the board in the drawings. Auto: the boards the "
             "question names, else all four.")]
    language = LANGUAGES[st.segmented_control("Answer language", list(LANGUAGES),
                                              default="Auto") or "Auto"]
    with st.expander("Retrieval", icon=":material/tune:"):
        top_k = st.slider("Chunks in the prompt (TOP_K)", 1, 10, settings.top_k)
        hybrid = st.toggle("Hybrid search (BM25)", settings.use_hybrid)
        use_rerank = st.toggle("Local reranker", settings.use_rerank)
        st.caption("Both are on by default; switch them off only to compare.")
    diagnostics = st.toggle("Diagnostic mode", help="Under each answer: the retrieved chunks "
                            "and their scores, the prompt, the model's JSON and the time per step.")

question = st.chat_input("Ask about the Pico, Pico W, Pico 2 or Pico 2 W...")
question = question or st.session_state.pop("pending", None)

st.title("PicoRAG", anchor=False, icon=":material/memory:")
st.caption("Ask in English or French about the Raspberry Pi Pico, Pico W, Pico 2 or Pico 2 W. "
           "Answers come only from the official datasheets, cite their pages, and come with a "
           "drawing when it helps.")

if not st.session_state.messages and not question:
    st.markdown("**Try a question:**")
    columns = st.columns(2)
    for i, example in enumerate(EXAMPLES):
        columns[i % 2].button(example, key=f"example-{i}", on_click=ask_example, args=(example,),
                              width="stretch", wrap=True)

for n, m in enumerate(st.session_state.messages):
    with st.chat_message(m["role"], avatar=AVATARS[m["role"]]):
        if m["role"] == "user":
            st.markdown(escape(m["content"]))
        else:
            show_answer(m["result"], n, diagnostics)

if question:
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user", avatar=AVATARS["user"]):
        st.markdown(escape(question))
    with st.chat_message("assistant", avatar=AVATARS["assistant"]):
        model = assistant.llm.deployment if assistant.llm else "the model"
        steps = {"search": "Searching the datasheets...",
                 "write": f"Writing the answer with {model}...", "draw": "Drawing the views..."}
        progress = st.empty()
        with progress.status(steps["search"]) as status:
            result = assistant.answer(
                question, history, st.session_state.spec, board=board, language=language,
                on_step=lambda step: status.update(label=steps[step]),
                top_k=top_k, use_hybrid=hybrid, use_rerank=use_rerank)
        progress.empty()
        n = len(st.session_state.messages)
        show_answer(result, n, diagnostics)
    st.session_state.messages.append({"role": "assistant", "content": result.answer,
                                      "result": result})
    st.session_state.spec = result.spec or st.session_state.spec

st.caption(FOOTER)
with st.sidebar:
    st.divider()
    row = st.container(horizontal=True)
    row.button("Clear", icon=":material/delete:", on_click=clear,
               disabled=not st.session_state.messages)
    row.download_button("Conversation", conversation_markdown(st.session_state.messages),
                        "picorag_conversation.md", "text/markdown", icon=":material/download:",
                        disabled=not st.session_state.messages, on_click="ignore")
