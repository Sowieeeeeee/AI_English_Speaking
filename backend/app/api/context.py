from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.app.services.context_extractor import extract_context_material

router = APIRouter(prefix="/context", tags=["context"])


@router.post("/preview")
async def preview_context(
    scenario_id: str = Form(...),
    context_file: UploadFile = File(...),
) -> dict:
    """Extract a material preview without creating a session or calling dialogue models."""
    try:
        material = await extract_context_material(scenario_id, context_file)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not preview material: {exc}") from exc
    return {
        "context_type": material.get("context_type", ""),
        "label_zh": material.get("label_zh", ""),
        "label_en": material.get("label_en", ""),
        "filename": material.get("filename", ""),
        "char_count": int(material.get("char_count") or 0),
        "preview": material.get("preview", ""),
        "excerpt": material.get("excerpt", ""),
        "extraction_method": material.get("extraction_method", ""),
        "page_count": int(material.get("page_count") or 0),
        "outline_text": material.get("outline_text", ""),
        "sections": material.get("sections", []),
        "pages": material.get("pages", []),
        "structure_version": material.get("structure_version"),
        "ocr_partial": bool(material.get("ocr_partial", False)),
    }
