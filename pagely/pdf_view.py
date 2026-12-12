"""Render a page of the original document (with the cited passage highlighted) for the source viewer."""
from __future__ import annotations

import io
import re
from pathlib import Path


def fitz_module():
    """PyMuPDF if it is really installed, else None.

    Newer releases import as `pymupdf`; older ones as `fitz`. An unrelated PyPI package is also called `fitz`
    (it has no `open`), so a bare `import fitz` can succeed and still not be PyMuPDF."""
    for name in ("pymupdf", "fitz"):
        try:
            mod = __import__(name)
        except ImportError:
            continue
        if hasattr(mod, "open"):
            return mod
    return None


def _candidates(quote: str) -> list[str]:
    q = re.sub(r"\s+", " ", quote).strip()
    out = [q]
    words = q.split()
    for i in range(0, len(words), 6):  # fall back to short word windows (line wraps break long searches)
        seg = " ".join(words[i : i + 7])
        if len(seg) > 12:
            out.append(seg)
    return out


def render_page(file_path: str, page: int, quote: str | None = None, zoom: float = 1.6) -> bytes | None:
    """PNG bytes of one PDF page (1-indexed), highlighting `quote` when PyMuPDF is available; None if it can't be rendered."""
    p = Path(file_path)
    if p.suffix.lower() != ".pdf" or not p.exists():
        return None
    fz = fitz_module()
    if fz is not None:
        try:
            with fz.open(p) as pdf:
                pg = pdf[max(0, min(page - 1, len(pdf) - 1))]
                if quote:
                    for cand in _candidates(quote):
                        for rect in pg.search_for(cand):
                            pg.add_highlight_annot(rect)
                return pg.get_pixmap(matrix=fz.Matrix(zoom, zoom)).tobytes("png")
        except Exception:
            pass  # fall through to the pdfium renderer (no highlighting)
    try:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(p))
        img = pdf[max(0, min(page - 1, len(pdf) - 1))].render(scale=zoom).to_pil()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None
