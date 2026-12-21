"""Download the corpus listed in corpus/corpus.yaml and record each file's version."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import re
import sys
import urllib.request
from pathlib import Path

import pymupdf
import yaml

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus" / "corpus.yaml"
SOURCES = ROOT / "corpus" / "SOURCES.md"
HEADER = ("# Corpus documents. scripts/download_corpus.py fills in source_url (after\n"
          "# redirects), sha256, pages, build and downloaded.\n")


def fetch(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "pico-rag-corpus/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data, final = r.read(), r.geturl()
    if not data.startswith(b"%PDF-"):
        raise ValueError("the server did not return a PDF")
    return data, final


def build_string(doc: pymupdf.Document) -> str:
    for i in range(min(4, doc.page_count)):
        m = re.search(r"Release\n(\S+)\nBuild date\n(\S+)\nBuild version\n(\S+)",
                      doc[i].get_text())
        if m:
            date = re.sub(r"^(\d\d)/(\d\d)/(\d{4})$", r"\3-\2-\1", m[2])
            return f"release {m[1]}, built {date} ({m[3]})"
    return ""


def blank_pages(doc: pymupdf.Document) -> list[int]:
    blank = []
    for page in doc:
        if page.get_text().strip():
            continue
        area = abs(page.rect)
        if not any(abs(pymupdf.Rect(im["bbox"]) & page.rect) >= 0.9 * area
                   for im in page.get_image_info()):
            blank.append(page.number + 1)
    return blank


def check(d: dict, path: Path, fresh: bool) -> list[str]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if d.get("sha256") and digest != d["sha256"] and not fresh:
        return ["the file differs from the recorded SHA-256 (--refresh fetches it again)"]
    d["sha256"] = digest
    problems = []
    with pymupdf.open(path) as doc:
        d["pages"] = doc.page_count
        d["build"] = build_string(doc)
        if doc.metadata.get("title") != d["title"]:
            problems.append(f"the PDF's title is {doc.metadata.get('title')!r}")
        if not d["build"]:
            problems.append("no build string on the colophon page")
        if blank := blank_pages(doc):
            problems.append(f"no text on page(s) {blank}")
    return problems


def write_sources(docs: list[dict]) -> None:
    lines = ["# Corpus sources", "",
             "The PDFs are not in the repository: `scripts/download_corpus.py` downloads them",
             "and `corpus.yaml` records each one's SHA-256.",
             "Licence: https://creativecommons.org/licenses/by-nd/4.0/", "",
             "| Document | File | Version | Downloaded | Licence |", "|---|---|---|---|---|"]
    for d in docs:
        lines.append(f"| [{d['title']}]({d['source_url']}) | `{d['file']}` | {d['build']} "
                     f"| {d['downloaded']} | © {d['publisher']}, {d['licence']} |")
    SOURCES.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--refresh", action="store_true", help="download every file again")
    args = ap.parse_args()
    corpus = yaml.safe_load(CORPUS.read_text(encoding="utf-8"))
    docs, failed = corpus["documents"], False
    print(f"{'id':19} {'board':8} {'pages':>5} {'MB':>5}  {'build':44} sha256")
    for d in docs:
        path = ROOT / d["file"]
        fresh = args.refresh or not path.exists()
        if fresh:
            try:
                data, d["source_url"] = fetch(d["source_url"])
            except Exception as exc:
                print(f"{d['id']:19} download failed: {exc}")
                failed = True
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            d["downloaded"] = dt.date.today().isoformat()
        problems = check(d, path, fresh)
        failed = failed or bool(problems)
        print(f"{d['id']:19} {d['board']:8} {d['pages']:>5} {path.stat().st_size / 1e6:>5.1f}  "
              f"{d['build']:44} {d['sha256'][:12]}")
        for p in problems:
            print(f"  ! {p}")
    print(f"\n{len(docs)} documents, {sum(d['pages'] for d in docs)} pages")
    CORPUS.write_text(HEADER + yaml.safe_dump(corpus, sort_keys=False, allow_unicode=True,
                                              width=200), encoding="utf-8")
    write_sources(docs)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
