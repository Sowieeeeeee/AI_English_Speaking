"""Render PDF pages to PNG bytes for OCR fallback."""

import io

from backend.app.core.upload_limits import MAX_OCR_PAGES, PDF_RENDER_SCALE

RENDER_SCALE = PDF_RENDER_SCALE


def pdf_page_count(data: bytes) -> int:
    try:
        import fitz
    except ImportError:
        try:
            from pypdf import PdfReader

            return len(PdfReader(io.BytesIO(data)).pages)
        except ImportError:
            return 0

    doc = fitz.open(stream=data, filetype="pdf")
    try:
        return doc.page_count
    finally:
        doc.close()


def pdf_pages_to_png_bytes(data: bytes, *, max_pages: int = MAX_OCR_PAGES) -> list[bytes]:
    try:
        import fitz
    except ImportError as exc:
        raise RuntimeError("PDF OCR requires pymupdf. Install with: pip install pymupdf") from exc

    doc = fitz.open(stream=data, filetype="pdf")
    images: list[bytes] = []
    matrix = fitz.Matrix(RENDER_SCALE, RENDER_SCALE)
    try:
        for index, page in enumerate(doc):
            if index >= max_pages:
                break
            pixmap = page.get_pixmap(matrix=matrix, alpha=False)
            images.append(pixmap.tobytes("png"))
    finally:
        doc.close()
    return images
