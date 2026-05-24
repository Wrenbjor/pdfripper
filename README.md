# pdfripper

Convert PDFs to clean Markdown, optimized for LLM token efficiency. Images and graphics are stripped, whitespace is collapsed, and structure (headings, lists, tables) is preserved — so the output feeds into an AI context window without wasting tokens on visual noise.

Ships with a drag-and-drop web UI, a CLI, and a Python API. Batch conversion uses a thread pool so dozens of PDFs process in parallel.

## Why

LLM context windows are expensive. A PDF dumped as raw extracted text wastes tokens on:

- Image data and references you don't need
- Page-break artifacts and runs of blank lines
- Layout cruft from OCR-style extractors

pdfripper produces compact, structured Markdown intended for direct ingestion into Claude, GPT, embeddings, RAG pipelines, etc.

## Features

- Drag-and-drop web UI — drop any number of PDFs, watch them convert live, download `.md` files individually or as a ZIP
- CLI for scripting (`pdfripper input.pdf -o output.md`)
- Python API (`from pdfripper import convert_pdf`)
- Parallel batch conversion (one thread per CPU by default)
- Page-range selection (`--pages 1,3,5-9`)
- Token-optimization pass: collapses blank lines, strips trailing whitespace, removes leftover image refs
- No OCR dependency — works on text-based PDFs without needing Tesseract installed

## Install

### With uv (recommended)

```bash
git clone git@github.com:Wrenbjor/pdfripper.git
cd pdfripper
uv sync
```

`uv sync` reads `uv.lock` and gives you a reproducible install.

### With pip

```bash
git clone git@github.com:Wrenbjor/pdfripper.git
cd pdfripper
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

Requires Python 3.10+.

## Usage

### Web UI

```bash
uv run pdfripper-web
# or, with pip install:
pdfripper-web
```

Open <http://127.0.0.1:8765> in your browser. Drag PDFs onto the page (or click to pick, or Ctrl+V to paste). They convert in parallel; download each result or grab everything as a ZIP.

Converted files persist on disk at `./pdfripper_output/markdown/` so you can also grab them from the terminal.

**Environment variables:**

| Variable | Default | Purpose |
|---|---|---|
| `PDFRIPPER_HOST` | `127.0.0.1` | Bind address. Set to `0.0.0.0` to expose on your LAN. |
| `PDFRIPPER_PORT` | `8765` | Server port. |
| `PDFRIPPER_WORKERS` | `cpu_count` | Conversion thread pool size. |
| `PDFRIPPER_WORK_DIR` | `./pdfripper_output` | Where uploads and `.md` output live. |

### CLI

```bash
# Convert a single PDF to stdout
uv run pdfripper input.pdf

# Write to a file
uv run pdfripper input.pdf -o output.md

# Specific pages (1-indexed)
uv run pdfripper input.pdf -p 1,3,5-9

# Skip the optimization pass (raw markdown from extractor)
uv run pdfripper input.pdf --raw
```

### Python API

```python
from pdfripper import convert_pdf, optimize_markdown

# Convert and get the markdown string
md = convert_pdf("paper.pdf")

# Specific pages
md = convert_pdf("paper.pdf", pages=[0, 2, 4])

# Skip the optimization pass
md = convert_pdf("paper.pdf", optimize=False)

# Just run the optimizer on existing markdown
clean = optimize_markdown(some_markdown_string)
```

## How it works

- **Extraction:** uses [`pymupdf4llm`](https://pymupdf.readthedocs.io/en/latest/pymupdf4llm/) via its underlying pure-text helper (`pymupdf4llm.helpers.pymupdf_rag.to_markdown`). The default `pymupdf4llm.to_markdown` entry point now routes through a layout-aware path that requires Tesseract OCR even for text-only PDFs; pdfripper bypasses that for speed and to avoid the system-level OCR dependency.
- **Optimization:** a small post-processor strips image refs, page-break horizontal rules, trailing whitespace, and collapses 3+ consecutive blank lines down to 2. Tunable in `src/pdfripper/converter.py`.
- **Parallelism:** the web server uses a `ThreadPoolExecutor` sized to your CPU count. PyMuPDF releases the GIL during extraction, so threading gives real parallelism without the cross-process pickling issues that process pools hit with PyMuPDF's SWIG-wrapped objects.

## Running the tests

```bash
uv run pytest
```

## Project layout

```
src/pdfripper/
  converter.py        # convert_pdf() + optimize_markdown()
  cli.py              # pdfripper CLI entrypoint
  web.py              # FastAPI app + thread pool + endpoints
  static/index.html   # drag-and-drop frontend
tests/
  test_converter.py
```

## Notes and limitations

- Text-based PDFs only. Scanned/image-only PDFs will produce empty or near-empty output — pdfripper deliberately skips OCR. If you need OCR, use `pymupdf4llm` directly or run Tesseract upstream.
- The web server stores batch state in memory; output `.md` files persist on disk but the batch grouping is lost on restart.
- The web server binds to `127.0.0.1` by default. Treat any non-loopback binding as exposing an unauthenticated upload endpoint.
