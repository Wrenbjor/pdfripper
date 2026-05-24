from __future__ import annotations

import re
from pathlib import Path

# Bypass pymupdf4llm.to_markdown — since v1.27 it routes through pymupdf-layout,
# which initializes Tesseract even for text-only PDFs and fails if language data
# isn't installed. The underlying RAG helper is pure text extraction over PyMuPDF.
from pymupdf4llm.helpers.pymupdf_rag import to_markdown as _pymupdf_rag_to_markdown

# Matches 3+ consecutive newlines (with optional whitespace between) — collapse to 2.
_MULTI_BLANK = re.compile(r"(?:[ \t]*\n){3,}")
# Trailing whitespace on each line.
_TRAILING_WS = re.compile(r"[ \t]+$", re.MULTILINE)
# Markdown image syntax left behind by edge cases: ![alt](path) and bare image refs.
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
# Horizontal-rule noise pymupdf4llm sometimes inserts between pages.
_HR_RUN = re.compile(r"\n-{3,}\n(?:[ \t]*\n)*-{3,}\n")


def convert_pdf(
    pdf_path: str | Path,
    *,
    pages: list[int] | None = None,
    optimize: bool = True,
) -> str:
    """Convert a PDF to LLM-optimized markdown. Images and graphics are stripped."""
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        raise FileNotFoundError(pdf_path)

    md = _pymupdf_rag_to_markdown(
        str(pdf_path),
        pages=pages,
        write_images=False,
        embed_images=False,
        ignore_images=True,
        ignore_graphics=True,
        show_progress=False,
    )
    return optimize_markdown(md) if optimize else md


def optimize_markdown(md: str) -> str:
    """Strip image refs and collapse whitespace to reduce token count."""
    md = _MD_IMAGE.sub("", md)
    md = _HR_RUN.sub("\n\n", md)
    md = _TRAILING_WS.sub("", md)
    md = _MULTI_BLANK.sub("\n\n", md)
    return md.strip() + "\n"
