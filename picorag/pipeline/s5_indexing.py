"""Step 5, indexing and storage."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import NotFoundError
from rank_bm25 import BM25Okapi

from picorag.pipeline.s1_loading import ROOT
from picorag.pipeline.s3_chunking import CHUNKS, read_chunks
from picorag.pipeline.s4_embeddings import embed

INDEX = ROOT / "data" / "index" / "chroma"
COLLECTION = "chunks"
TOKEN = re.compile(r"\w+(?:\.\d+)*(?:\(\w+\))?")
STOPWORDS = frozenset("""a an and are as at be by can could do does for from had has have how i
if in into is it its me my of on or should so than that the their then there these this those to
was we were what when where which while who why will with would you your""".split())
FLAT = ("doc_id", "board", "type", "doc_title", "source_url",
        "pdf_page", "printed_page", "pdf_page_end", "printed_page_end")


def metadata(chunk: dict) -> dict:
    return {**{k: chunk[k] for k in FLAT}, "section": " > ".join(chunk["section_path"])}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def client() -> chromadb.ClientAPI:
    return chromadb.PersistentClient(path=str(INDEX),
                                     settings=ChromaSettings(anonymized_telemetry=False))


def build_index(model_name: str, path: Path = CHUNKS) -> chromadb.Collection:
    chunks = read_chunks(path)
    vectors = embed([c["embed_text"] for c in chunks], model_name, progress=True)
    db = client()
    try:
        db.delete_collection(COLLECTION)
    except NotFoundError:
        pass
    collection = db.create_collection(
        COLLECTION, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None,
        metadata={"embedding_model": model_name, "chunks_sha256": digest(path)})
    collection.add(ids=[c["chunk_id"] for c in chunks], embeddings=vectors.tolist(),
                   documents=[c["text"] for c in chunks], metadatas=[metadata(c) for c in chunks])
    return collection


def open_index(model_name: str, path: Path = CHUNKS) -> chromadb.Collection:
    try:
        collection = client().get_collection(COLLECTION, embedding_function=None)
    except NotFoundError:
        raise RuntimeError("No vector index yet: run python scripts/build_index.py") from None
    built = collection.metadata or {}
    if built.get("embedding_model") != model_name:
        raise RuntimeError(f"The index was built with {built.get('embedding_model')}, not "
                           f"{model_name}: run python scripts/build_index.py")
    if built.get("chunks_sha256") != digest(path):
        raise RuntimeError(f"{path.name} changed since the index was built: "
                           "run python scripts/build_index.py")
    return collection


def describe(collection: chromadb.Collection) -> str:
    first = collection.get(limit=1, include=["embeddings"])["embeddings"]
    dims = len(first[0]) if len(first) else 0
    space = (collection.configuration_json or {}).get("hnsw", {}).get("space", "cosine")
    model = (collection.metadata or {}).get("embedding_model", "unknown model")
    return f"{collection.count()} vectors of {dims} dimensions ({model}), HNSW index, {space} distance"


def board_filter(boards: list[str] | None) -> dict | None:
    if not boards:
        return None
    return {"board": boards[0] if len(boards) == 1 else {"$in": list(boards)}}


def dense_search(collection: chromadb.Collection, vector: list[float], k: int = 20,
                 boards: list[str] | None = None) -> list[tuple[str, float]]:
    found = collection.query(query_embeddings=[vector], n_results=k, include=["distances"],
                             where=board_filter(boards))
    return [(i, 1 - d) for i, d in zip(found["ids"][0], found["distances"][0])]


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]


class BM25Index:
    def __init__(self, chunks: list[dict]):
        self.chunks = chunks
        self.bm25 = BM25Okapi([tokens(c["embed_text"]) for c in chunks])

    def search(self, query: str, k: int = 20,
               boards: list[str] | None = None) -> list[tuple[str, float]]:
        scores = self.bm25.get_scores(tokens(query))
        hits = [(c["chunk_id"], float(s)) for c, s in zip(self.chunks, scores)
                if s > 0 and (not boards or c["board"] in boards)]
        return sorted(hits, key=lambda hit: -hit[1])[:k]
