"""Extract text from uploaded TXT/MD/PDF/images for LLM context injection."""

import io
from pathlib import Path

from fastapi import HTTPException, UploadFile

from backend.app.core.context_types import ScenarioContextSpec, get_context_spec
from backend.app.core.upload_limits import (
    DIALOGUE_EXCERPT_CHARS,
    MAX_CONTEXT_CHARS,
    MAX_FILE_BYTES,
    MAX_FILE_MB,
    PREVIEW_CHARS,
)
from backend.app.core.context_excerpt import truncate_text
from backend.app.services import document_ocr, material_structure, pdf_render

TEXT_EXTENSIONS = {".txt", ".md"}
PDF_EXTENSIONS = {".pdf"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_EXTENSIONS = TEXT_EXTENSIONS | PDF_EXTENSIONS | IMAGE_EXTENSIONS

IMAGE_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _normalize_extension(filename: str) -> str:
    return Path(filename or "").suffix.lower()


def _extract_pdf_pages(data: bytes) -> tuple[list[dict], int]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise HTTPException(
            status_code=500,
            detail="PDF support not installed (pypdf).",
        ) from exc

    reader = PdfReader(io.BytesIO(data))
    page_count = len(reader.pages)
    pages: list[dict] = []
    for index, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append({"page": index, "text": text, "char_count": len(text)})
    return pages, page_count


def _decode_text_bytes(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise HTTPException(status_code=400, detail="Could not decode text file.")


def _pages_from_text(text: str) -> tuple[list[dict], int]:
    cleaned = (text or "").strip()
    if not cleaned:
        return [], 0
    return [{"page": 1, "text": cleaned, "char_count": len(cleaned)}], 1


async def _ocr_pdf_pages(
    data: bytes,
    scenario_id: str,
) -> tuple[list[dict], int, bool]:
    try:
        page_images = pdf_render.pdf_pages_to_png_bytes(data)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    page_count = pdf_render.pdf_page_count(data) or len(page_images)
    if not page_images:
        return [], page_count, False

    pages: list[dict] = []
    used_mock = True
    for index, image_bytes in enumerate(page_images, start=1):
        text, mock = await document_ocr.ocr_image_bytes(
            image_bytes,
            "image/png",
            scenario_id=scenario_id,
        )
        cleaned = (text or "").strip()
        if cleaned:
            pages.append({"page": index, "text": cleaned, "char_count": len(cleaned)})
        used_mock = used_mock and mock
    return pages, page_count, used_mock


async def _extract_structured_content(
    data: bytes,
    filename: str,
    scenario_id: str,
) -> tuple[list[dict], int, str, bool, bool]:
    """
    Returns (pages, page_count, extraction_method, used_mock_ocr, ocr_partial).
    """
    ext = _normalize_extension(filename)

    if ext in TEXT_EXTENSIONS:
        text = _decode_text_bytes(data)
        pages, page_count = _pages_from_text(text)
        return pages, page_count, "text", False, False

    if ext in IMAGE_EXTENSIONS:
        mime = IMAGE_MIME_BY_EXT.get(ext, "image/png")
        text, used_mock = await document_ocr.ocr_image_bytes(
            data,
            mime,
            scenario_id=scenario_id,
        )
        pages, page_count = _pages_from_text(text)
        return pages, page_count, "ocr", used_mock, False

    if ext in PDF_EXTENSIONS:
        pages, page_count = _extract_pdf_pages(data)
        if pages:
            return pages, page_count, "text", False, False
        ocr_pages, ocr_page_count, used_mock = await _ocr_pdf_pages(data, scenario_id)
        ocr_partial = bool(ocr_page_count > len(ocr_pages))
        return ocr_pages, ocr_page_count, "ocr", used_mock, ocr_partial

    raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")


def _truncate(text: str, limit: int = MAX_CONTEXT_CHARS) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _preview(text: str, limit: int = PREVIEW_CHARS) -> str:
    one_line = " ".join((text or "").split())
    if len(one_line) <= limit:
        return one_line
    return one_line[: limit - 3] + "..."


def _prompt_label(spec: ScenarioContextSpec) -> str:
    if spec.context_type == "resume":
        return (
            "Use the candidate resume below. Ask relevant interview questions "
            "and reference real details. Do not invent experiences not in the resume."
        )
    if spec.context_type == "menu":
        return (
            "Use the restaurant menu below. Guide ordering using actual item names "
            "and prices when available. Do not invent dishes not on the menu."
        )
    if spec.context_type == "reference":
        return (
            "Use the reference material below alongside the learner's scene description. "
            "Ground the conversation in real details from the document. "
            "Do not invent facts not in the material."
        )
    return (
        "Use the meeting materials below. Ask status questions and discuss topics "
        "that appear in the slides/document. Stay aligned with the material."
    )


async def extract_context_material(
    scenario_id: str,
    upload: UploadFile,
) -> dict:
    spec = get_context_spec(scenario_id)
    if spec is None:
        raise HTTPException(status_code=400, detail=f"No context upload for scenario: {scenario_id}")

    filename = upload.filename or "upload"
    ext = _normalize_extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"File too large (max {MAX_FILE_MB} MB).",
        )

    try:
        pages, page_count, extraction_method, mock_ocr, ocr_partial = (
            await _extract_structured_content(data, filename, scenario_id)
        )
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=f"OCR failed: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not parse uploaded file: {exc}") from exc

    if not pages:
        raise HTTPException(
            status_code=400,
            detail=(
                "No readable text found. If this is a scanned or image-based PDF, "
                "try a clearer file or upload a PNG/JPG photo of the document."
            ),
        )

    structure = material_structure.build_structure(
        pages,
        page_count=page_count,
        ocr_partial=ocr_partial,
    )
    raw_text = material_structure.assemble_excerpt_from_pages(structure["pages"])
    excerpt = _truncate(raw_text)
    excerpt_summary = truncate_text(raw_text, DIALOGUE_EXCERPT_CHARS)

    result = {
        "context_type": spec.context_type,
        "label_zh": spec.label_zh,
        "label_en": spec.label_en,
        "filename": filename,
        "char_count": len(excerpt),
        "preview": _preview(excerpt),
        "excerpt": excerpt,
        "excerpt_summary": excerpt_summary,
        "prompt_label": _prompt_label(spec),
        "extraction_method": extraction_method,
        "mock_ocr": mock_ocr,
        **structure,
    }
    return result


def build_context_material_from_text(
    scenario_id: str,
    text: str,
    *,
    filename: str = "selected-material.txt",
) -> dict:
    """Build a material record from text explicitly selected by the client.

    This path intentionally receives only the confirmed excerpt. It cannot recover
    or forward text that the client left out of the selection.
    """
    spec = get_context_spec(scenario_id)
    if spec is None:
        raise HTTPException(status_code=400, detail=f"No context upload for scenario: {scenario_id}")
    selected = (text or "").strip()
    if not selected:
        raise HTTPException(status_code=400, detail="Selected material is empty.")
    if len(selected) > MAX_CONTEXT_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"Selected material is too long (max {MAX_CONTEXT_CHARS} characters).",
        )
    pages, page_count = _pages_from_text(selected)
    structure = material_structure.build_structure(pages, page_count=page_count)
    excerpt = _truncate(material_structure.assemble_excerpt_from_pages(structure["pages"]))
    return {
        "context_type": spec.context_type,
        "label_zh": spec.label_zh,
        "label_en": spec.label_en,
        "filename": filename or "selected-material.txt",
        "char_count": len(excerpt),
        "preview": _preview(excerpt),
        "excerpt": excerpt,
        "excerpt_summary": truncate_text(excerpt, DIALOGUE_EXCERPT_CHARS),
        "prompt_label": _prompt_label(spec),
        "extraction_method": "selected-text",
        "mock_ocr": False,
        **structure,
    }
