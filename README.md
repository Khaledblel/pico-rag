# PicoRAG

[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-2f9e44)](LICENSE)
[![App: Streamlit](https://img.shields.io/badge/app-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io)
[![LLM: Azure OpenAI](https://img.shields.io/badge/LLM-Azure%20OpenAI-0078D4)](https://azure.microsoft.com/products/ai-services/openai-service)
[![Vector store: Chroma](https://img.shields.io/badge/vector%20store-Chroma-E8590C)](https://www.trychroma.com)
[![Questions: English or French](https://img.shields.io/badge/questions-English%20%7C%20French-1C7ED6)](#use-it)

Ask a question in English or French about the Raspberry Pi **Pico, Pico W, Pico 2 or Pico 2 W**. PicoRAG answers only from the four official datasheets, citing their pages. When a picture helps, it also draws the answer: a **board view** (which pins), a **schematic** (how the parts connect) or a **breadboard** (how to build it). The language model picks the views, or none.

<p align="center"><img src="docs/app_answer.png" alt="PicoRAG answering a build question, with its sources and a breadboard view" width="760"></p>

## Install and run

You need Python 3.12, about 10 GB of free disk space and an Azure OpenAI chat deployment.

```bash
git clone https://github.com/Khaledblel/pico-rag.git
cd pico-rag
python3.12 -m venv .venv            # Windows: py -3.12 -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements-ingest.txt
cp .env.example .env                # Windows: copy; then fill in the three settings below
python scripts/make_parts.py        # breadboard parts, downloaded from Fritzing and Raspberry Pi
python scripts/download_corpus.py   # the four datasheets, downloaded from Raspberry Pi
python scripts/ingest.py            # Docling parses them into chunks (about 7 min; its models: 0.5 GB)
python scripts/build_index.py       # embeds the chunks; the first run downloads bge-m3 (about 2 GB)
streamlit run app/streamlit_app.py  # the first start downloads the reranker (about 2 GB)
```

On Linux without a GPU, install the much smaller CPU-only PyTorch before the requirements:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

For the exact versions tested (Linux, Python 3.12), install `requirements-lock.txt` instead of `requirements-ingest.txt`.

The three settings in `.env`:

| Setting | Value |
|---|---|
| `AZURE_OPENAI_ENDPOINT` | your resource's endpoint, such as `https://<name>.openai.azure.com` |
| `AZURE_OPENAI_API_KEY` | its key |
| `AZURE_OPENAI_CHAT_DEPLOYMENT` | the name of your chat deployment |

`.env` is gitignored, so the key never reaches the repository. Without these settings the app still starts and names what is missing. `.env.example` describes the other settings.

An answer takes about 15 s on a 2-core CPU, mostly for the local reranker; `USE_RERANK=false` in `.env` brings it to about 3 s.

## Use it

- **In the app**, ask a question or click an example. Each answer shows its status, its sources (each a link to its PDF page) and the drawn views, with SVG and PNG downloads. The sidebar sets the board, the answer language and the retrieval; **diagnostic mode** shows the retrieved chunks with their scores, the prompt, the model's JSON and the time per step.
- **From the command line**: `python -m picorag.answer "Where is GP28 on the Pico 2 W?"`. Several questions make one conversation; `--save DIR` writes the drawings.

| A French question, answered with a board view | Diagnostic mode: the retrieved chunks and their scores |
|---|---|
| ![A French question about GP28, answered with a board view](docs/app_french.png) | ![The diagnostic panel, listing the retrieved chunks with their scores](docs/app_diagnostics.png) |

## How it works

![The pipeline: five ingestion steps run before any question, then retrieval, augmentation and generation for each question](docs/architecture.svg)

Everything runs locally except step 8. Steps 1 to 5 run once, at install.

| Step | Code (`picorag/pipeline/`) | What it does |
|---|---|---|
| 1 Loading | `s1_loading.py` | PyMuPDF reads each page, with its PDF and printed page numbers |
| 2 Parsing | `s2_parsing.py` | Docling finds headings, tables and figures, and reads the pinout drawings by OCR |
| 3 Chunking | `s3_chunking.py` | text, table and figure chunks within sections, tagged with board, document, section and pages |
| 4 Embeddings | `s4_embeddings.py` | `BAAI/bge-m3`, multilingual |
| 5 Indexing | `s5_indexing.py` | Chroma (cosine) and BM25 |
| 6 Retrieval | `s6_retrieval.py` | board filter, dense and BM25 search, rank fusion, reranker `BAAI/bge-reranker-v2-m3`, top 6 |
| 7 Augmentation | `s7_augmentation.py` | the prompt: rules, numbered sources, the board's pinout, the question |
| 8 Generation | `s8_generation.py` | Azure OpenAI with strict JSON; citations checked; says so when the datasheets don't answer |

The model never draws: it returns a small spec, which `picorag/diagrams/` checks against the board's pinout, then draws.

To look inside: `python -m picorag.pipeline.s3_chunking <chunk id>` prints a chunk with its metadata, `python scripts/build_index.py --info` the index's size, and `python -m picorag.pipeline.s6_retrieval "<question>"` every retrieval stage's scores.

## Credits

- Code: MIT ([LICENSE](LICENSE)).
- Datasheets: © Raspberry Pi Ltd, CC BY-ND 4.0 (downloaded, not redistributed; [sources and versions](corpus/SOURCES.md)).
- Breadboard art: Raspberry Pi's Fritzing parts (downloaded, not redistributed); LED, resistor and pushbutton: Fritzing core parts, CC BY-SA 3.0.
- Built with [Docling](https://github.com/docling-project/docling), [sentence-transformers](https://www.sbert.net), [Chroma](https://www.trychroma.com), [rank-bm25](https://github.com/dorianbrown/rank_bm25), [schemdraw](https://schemdraw.readthedocs.io), [resvg](https://github.com/linebender/resvg) and [Streamlit](https://streamlit.io).
