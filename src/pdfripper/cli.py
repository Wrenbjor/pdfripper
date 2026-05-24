from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pdfripper.converter import convert_pdf


def _parse_pages(spec: str) -> list[int]:
    """Parse "1,3,5-9" into a zero-indexed page list for pymupdf4llm."""
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            out.extend(range(int(lo) - 1, int(hi)))
        else:
            out.append(int(part) - 1)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="pdfripper",
        description="Convert a PDF to token-optimized markdown for LLM consumption.",
    )
    p.add_argument("pdf", type=Path, help="Path to input PDF")
    p.add_argument(
        "-o", "--output",
        type=Path,
        help="Output .md file (default: stdout)",
    )
    p.add_argument(
        "-p", "--pages",
        help='Pages to convert, 1-indexed, e.g. "1,3,5-9" (default: all)',
    )
    p.add_argument(
        "--raw",
        action="store_true",
        help="Skip whitespace/image optimization passes",
    )
    args = p.parse_args(argv)

    pages = _parse_pages(args.pages) if args.pages else None
    md = convert_pdf(args.pdf, pages=pages, optimize=not args.raw)

    if args.output:
        args.output.write_text(md, encoding="utf-8")
        print(f"Wrote {len(md):,} chars → {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
