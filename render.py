#!/usr/bin/env python3
"""Turn a resume in Markdown into an ATS-friendly DOCX (and PDF when LibreOffice is installed).

  python render.py data/ID/resume.md      needs: pip install python-docx
"""
import re, shutil, subprocess, sys
from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm
from jobs import load_config


def add_text(par, text):
    for i, piece in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if piece:
            par.add_run(piece).bold = bool(i % 2)
    return par


def build(md):
    doc = Document()
    for s in doc.sections:
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(1.8)
        s.top_margin = s.bottom_margin = Cm(1.5)
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10)
    for style, size in (("Title", 20), ("Heading 1", 12), ("Heading 2", 10.5)):
        doc.styles[style].font.size = Pt(size)
    for line in md.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("## "):
            par = doc.add_heading(line[3:], 1)
        elif line.startswith("### "):
            par = doc.add_heading(line[4:], 2)
        elif line.startswith("# "):
            par = doc.add_heading(line[2:], 0)
        elif line.startswith("- "):
            par = add_text(doc.add_paragraph(style="List Bullet"), line[2:])
        else:
            par = add_text(doc.add_paragraph(), line)
        par.paragraph_format.space_after = Pt(2)
        if line.startswith("## "):
            par.paragraph_format.space_before = Pt(8)
    return doc


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    src = Path(sys.argv[1])
    out = src.parent / f"{load_config()['profile']['name']} CV.docx"
    build(src.read_text(encoding="utf-8")).save(out)
    print(out)
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if office:
        subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir", str(src.parent), str(out)],
                       check=True, stdout=subprocess.DEVNULL)
        print(out.with_suffix(".pdf"))
    else:
        print("LibreOffice not found: open the DOCX in Word and save it as PDF.")
