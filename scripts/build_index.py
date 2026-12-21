"""Build the vector index (steps 4 and 5)."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from picorag.config import load_settings  # noqa: E402
from picorag.pipeline import s5_indexing  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0])
    parser.add_argument("--info", action="store_true",
                        help="describe the index built before, without building it")
    args = parser.parse_args()
    model_name = load_settings().embedding_model
    where = s5_indexing.INDEX.relative_to(ROOT)
    if args.info:
        try:
            collection = s5_indexing.open_index(model_name)
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from None
        print(f"{where}: {s5_indexing.describe(collection)}")
        return
    start = time.perf_counter()
    try:
        collection = s5_indexing.build_index(model_name)
    except FileNotFoundError as exc:
        raise SystemExit(str(exc)) from None
    print(f"{where}: {s5_indexing.describe(collection)}, built in "
          f"{time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
