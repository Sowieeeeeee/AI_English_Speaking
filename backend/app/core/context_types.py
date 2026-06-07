"""Per-scenario upload types for PR-04c context materials."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ScenarioContextSpec:
    context_type: str
    label_zh: str
    hint_zh: str
    label_en: str
    hint_en: str
    accept_extensions: tuple[str, ...]


SCENARIO_CONTEXT_SPECS: dict[str, ScenarioContextSpec] = {
    "interview": ScenarioContextSpec(
        context_type="resume",
        label_zh="简历",
        hint_zh="支持 TXT/PDF/图片；扫描版 PDF 将自动 OCR 识别。",
        label_en="Resume",
        hint_en="TXT, PDF, or images; scanned PDFs use OCR automatically.",
        accept_extensions=(".txt", ".md", ".pdf", ".png", ".jpg", ".jpeg", ".webp"),
    ),
    "ordering": ScenarioContextSpec(
        context_type="menu",
        label_zh="菜单",
        hint_zh="支持 TXT/PDF/菜单照片；图片型 PDF 将自动 OCR 提取菜品。",
        label_en="Menu",
        hint_en="TXT, PDF, or menu photos; image PDFs use OCR to extract items.",
        accept_extensions=(".txt", ".md", ".pdf", ".png", ".jpg", ".jpeg", ".webp"),
    ),
    "meeting": ScenarioContextSpec(
        context_type="slides",
        label_zh="会议材料",
        hint_zh="支持 TXT/PDF/截图；扫描版材料将自动 OCR 识别。",
        label_en="Meeting materials",
        hint_en="TXT, PDF, or screenshots; scanned files use OCR automatically.",
        accept_extensions=(".txt", ".md", ".pdf", ".png", ".jpg", ".jpeg", ".webp"),
    ),
    "custom": ScenarioContextSpec(
        context_type="reference",
        label_zh="参考资料",
        hint_zh="可选上传任意参考资料；扫描版 PDF 将自动 OCR。",
        label_en="Reference material",
        hint_en="Optional reference file to ground the scene; scanned PDFs use OCR.",
        accept_extensions=(".txt", ".md", ".pdf", ".png", ".jpg", ".jpeg", ".webp"),
    ),
}


def get_context_spec(scenario_id: str) -> ScenarioContextSpec | None:
    return SCENARIO_CONTEXT_SPECS.get(scenario_id)
