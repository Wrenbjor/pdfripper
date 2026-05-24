from __future__ import annotations

from pathlib import Path

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfripper import convert_pdf, optimize_markdown


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    pdf = tmp_path / "sample.pdf"
    c = canvas.Canvas(str(pdf), pagesize=letter)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(72, 720, "Chapter One")
    c.setFont("Helvetica", 12)
    c.drawString(72, 690, "The quick brown fox jumps over the lazy dog.")
    c.drawString(72, 670, "Pack my box with five dozen liquor jugs.")
    c.showPage()
    c.setFont("Helvetica-Bold", 18)
    c.drawString(72, 720, "Chapter Two")
    c.setFont("Helvetica", 12)
    c.drawString(72, 690, "How vexingly quick daft zebras jump!")
    c.save()
    return pdf


def test_convert_extracts_text(sample_pdf: Path):
    md = convert_pdf(sample_pdf)
    assert "quick brown fox" in md
    assert "daft zebras" in md
    assert "Chapter One" in md
    assert "Chapter Two" in md


def test_convert_page_subset(sample_pdf: Path):
    md = convert_pdf(sample_pdf, pages=[0])
    assert "Chapter One" in md
    assert "Chapter Two" not in md


def test_optimize_collapses_blank_lines():
    noisy = "Hello\n\n\n\n\nWorld\n\n\n"
    out = optimize_markdown(noisy)
    assert out == "Hello\n\nWorld\n"


def test_optimize_strips_image_refs():
    noisy = "Before\n![alt text](image.png)\nAfter\n"
    out = optimize_markdown(noisy)
    assert "image.png" not in out
    assert "Before" in out and "After" in out


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        convert_pdf(tmp_path / "nope.pdf")
