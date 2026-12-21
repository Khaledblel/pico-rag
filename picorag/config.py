"""Settings, from the environment or a .env file at the repository root."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "prompts"
TEXT_BLOCK = re.compile(r"```text\n(.*?)```", re.S)
TRUE, FALSE = ("true", "1", "yes", "on"), ("false", "0", "no", "off")


@dataclass(frozen=True)
class Settings:
    embedding_model: str
    rerank_model: str
    use_hybrid: bool
    use_rerank: bool
    top_k: int
    min_score: float
    min_dense_score: float
    azure_endpoint: str = ""
    azure_api_key: str = field(default="", repr=False)
    azure_deployment: str = ""


def _get(name: str, default: str) -> str:
    return os.getenv(name) or default


def _flag(name: str, default: str) -> bool:
    value = _get(name, default).strip().lower()
    if value not in TRUE + FALSE:
        raise ValueError(f"{name} must be true or false, not {value!r}")
    return value in TRUE


def _number(name: str, default: str, kind: type[int] | type[float]) -> int | float:
    value = _get(name, default)
    try:
        return kind(value)
    except ValueError:
        raise ValueError(f"{name} must be a number, not {value!r}") from None


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        embedding_model=_get("EMBEDDING_MODEL", "BAAI/bge-m3"),
        rerank_model=_get("RERANK_MODEL", "BAAI/bge-reranker-v2-m3"),
        use_hybrid=_flag("USE_HYBRID", "true"),
        use_rerank=_flag("USE_RERANK", "true"),
        top_k=_number("TOP_K", "6", int),
        min_score=_number("MIN_SCORE", "0", float),
        min_dense_score=_number("MIN_DENSE_SCORE", "0", float),
        azure_endpoint=_get("AZURE_OPENAI_ENDPOINT", "").strip(),
        azure_api_key=_get("AZURE_OPENAI_API_KEY", "").strip(),
        azure_deployment=_get("AZURE_OPENAI_CHAT_DEPLOYMENT", "").strip())


def prompt(name: str) -> str:
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    return "\n\n".join(block.strip() for block in TEXT_BLOCK.findall(text))
