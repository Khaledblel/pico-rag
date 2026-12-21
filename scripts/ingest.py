"""Ingestion: load the corpus PDFs, parse them into clean pages and cut those into chunks."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from picorag.pipeline import s2_parsing, s3_chunking  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--refresh", action="store_true",
                        help="run Docling again instead of reading data/processed/docling/")
    args = parser.parse_args()
    start = time.perf_counter()
    pages = s2_parsing.parse_corpus(refresh=args.refresh)
    s2_parsing.write_pages(pages)
    chunks = s3_chunking.chunk_corpus(pages)
    s3_chunking.write_chunks(chunks)
    print(s2_parsing.summary(pages), "\n")
    print(s3_chunking.summary(chunks))
    print(f"\n{len(pages)} pages -> {s2_parsing.PAGES.relative_to(ROOT)}, "
          f"{len(chunks)} chunks -> {s3_chunking.CHUNKS.relative_to(ROOT)} "
          f"({time.perf_counter() - start:.0f} s)")


if __name__ == "__main__":
    main()
