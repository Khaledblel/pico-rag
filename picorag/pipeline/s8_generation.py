"""Step 8, answer generation: Azure OpenAI's JSON answer, then its checks."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from picorag.config import prompt
from picorag.diagrams.spec import ANSWER_SCHEMA, validate
from picorag.providers.llm import LLMError

REPAIR_PROMPT = "repair_v1"
CITATION = re.compile(r" ?\[(S\d+)\]")


@dataclass
class Generation:
    result: dict
    replies: list[str]
    gate: str = ""
    spec_errors: list[str] = field(default_factory=list)
    repaired: bool | None = None
    times: dict[str, float] = field(default_factory=dict)


def check(result: dict, source_ids: set[str]) -> str:
    if result["status"] != "answered":
        return "model"
    result["answer"] = CITATION.sub(lambda m: m[0] if m[1] in source_ids else "",
                                    result["answer"]).strip()
    cited = [*result["citations"], *(m[1] for m in CITATION.finditer(result["answer"]))]
    result["citations"] = list(dict.fromkeys(c for c in cited if c in source_ids))
    if not result["citations"]:
        result["status"] = "insufficient"
        return "citations"
    return ""


def spec_errors(result: dict) -> list[str]:
    diagram = result.get("diagram") or {}
    if result["status"] != "answered" or not diagram.get("views"):
        return []
    if not diagram.get("spec"):
        return ["Views were chosen but the spec is null: send a spec, or no views."]
    return validate(diagram["spec"])


def parse(reply: str) -> dict:
    try:
        return json.loads(reply)
    except json.JSONDecodeError:
        raise LLMError("The model's reply isn't valid JSON.") from None


def generate(messages: list[dict], source_ids: set[str], llm) -> Generation:
    start = time.perf_counter()
    reply = llm.json(messages, ANSWER_SCHEMA)
    g = Generation(parse(reply), [reply])
    g.gate = check(g.result, source_ids)
    g.times["answer"] = time.perf_counter() - start
    g.spec_errors = spec_errors(g.result)
    if g.spec_errors:
        start = time.perf_counter()
        errors = "\n".join(f"- {e}" for e in g.spec_errors)
        reply = llm.json([*messages, {"role": "assistant", "content": reply},
                          {"role": "user", "content": prompt(REPAIR_PROMPT).replace("{errors}", errors)}],
                         ANSWER_SCHEMA)
        g.replies.append(reply)
        g.result = parse(reply)
        g.gate = check(g.result, source_ids)
        g.repaired = not spec_errors(g.result)
        g.times["repair"] = time.perf_counter() - start
    return g
