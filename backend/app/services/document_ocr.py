"""OCR for image-based PDFs and image uploads via DashScope Qwen-VL-OCR."""

import asyncio
import base64
import logging

from backend.app.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_OCR_MODEL = "qwen-vl-ocr-2025-11-20"

MOCK_OCR_BY_SCENARIO: dict[str, str] = {
    "ordering": (
        "Appetizers\nSoup of the Day — $6\nCaesar Salad — $8\n"
        "Main Courses\nGrilled Salmon — $18\nRibeye Steak — $24\n"
        "Vegetable Pasta — $14\nDrinks\nHouse Wine — $7\nIced Tea — $3"
    ),
    "interview": (
        "Alex Chen — RF Antenna Engineer\n"
        "Experience: phased-array design, mmWave radar, satellite payloads.\n"
        "Skills: HFSS, antenna tuning, ADAS sensors."
    ),
    "meeting": (
        "Research Seminar Agenda\n"
        "Topic: Digital Signal Modulation and OFDM\n"
        "Discussion: channel estimation, BER performance, next experiments."
    ),
}

MOCK_OCR_DEFAULT = (
    "Sample document text for practice. Section A: overview. Section B: details."
)


def _effective_ocr_key() -> str:
    settings = get_settings()
    return (
        settings.ocr_api_key
        or settings.llm_api_key
        or settings.asr_api_key
        or ""
    ).strip()


def _ocr_task_for_scenario(scenario_id: str | None) -> str:
    if scenario_id == "ordering":
        return "document_parsing"
    return "document_parsing"


def _extract_ocr_text(response: object) -> str:
    try:
        output = response.output  # type: ignore[attr-defined]
        choices = output["choices"]
        content = choices[0]["message"]["content"]
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("text"):
                    return str(item["text"]).strip()
        if isinstance(content, str):
            return content.strip()
    except (AttributeError, KeyError, IndexError, TypeError) as exc:
        logger.warning("Unexpected OCR response shape: %s", exc)
    return ""


def _ocr_image_sync(
    image_bytes: bytes,
    mime_type: str,
    api_key: str,
    model: str,
    *,
    scenario_id: str | None = None,
) -> str:
    import dashscope

    dashscope.api_key = api_key
    data_url = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    messages = [
        {
            "role": "user",
            "content": [
                {
                    "image": data_url,
                    "min_pixels": 32 * 32 * 3,
                    "max_pixels": 32 * 32 * 8192,
                    "enable_rotate": True,
                }
            ],
        }
    ]
    response = dashscope.MultiModalConversation.call(
        api_key=api_key,
        model=model,
        messages=messages,
        ocr_options={"task": _ocr_task_for_scenario(scenario_id)},
    )
    status = getattr(response, "status_code", None)
    if status is not None and int(status) != 200:
        message = getattr(response, "message", None) or str(response)
        raise RuntimeError(f"OCR API error ({status}): {message}")

    text = _extract_ocr_text(response)
    if not text:
        raise RuntimeError("OCR returned empty text.")
    return text


async def ocr_image_bytes(
    image_bytes: bytes,
    mime_type: str = "image/png",
    *,
    scenario_id: str | None = None,
) -> tuple[str, bool]:
    """
    Extract text from a single image.
    Returns (text, used_mock).
    """
    settings = get_settings()
    if settings.mock_mode:
        text = MOCK_OCR_BY_SCENARIO.get(scenario_id or "", MOCK_OCR_DEFAULT)
        return text, True

    api_key = _effective_ocr_key()
    if not api_key:
        text = MOCK_OCR_BY_SCENARIO.get(scenario_id or "", MOCK_OCR_DEFAULT)
        return text, True

    model = settings.ocr_model or DEFAULT_OCR_MODEL
    text = await asyncio.to_thread(
        _ocr_image_sync,
        image_bytes,
        mime_type,
        api_key,
        model,
        scenario_id=scenario_id,
    )
    return text, False
