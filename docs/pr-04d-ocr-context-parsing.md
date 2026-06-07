# PR-04d：材料 OCR 解析增强

## 问题

PR-04c 仅用 **pypdf 抽取 PDF 文字层**。餐厅菜单、扫描件、设计稿导出的 PDF 常为纯图片，导致：

> `No readable text found in the file.`

根因是解析链路在 OCR 之前失败，而非 LLM 不理解菜单。

## 功能描述

在 PR-04c 上传能力之上，增强解析管线：

| 输入 | 解析策略 |
|------|----------|
| `.txt` / `.md` | 直接解码 |
| `.pdf` 有文字层 | pypdf 抽文本（`extraction_method: text`） |
| `.pdf` 无文字层 | 逐页渲染为 PNG → **Qwen-VL-OCR**（`extraction_method: ocr`） |
| `.png` / `.jpg` / `.jpeg` / `.webp` | 直接 OCR |

- 扫描版 PDF 最多处理 **5 页**（控制耗时与费用）
- 无百炼 Key 或 `MOCK_MODE=true` 时返回场景样例 OCR 文本，保证联调可测
- 响应新增 `extraction_method`；材料对象含 `mock_ocr`

## 实现思路

```text
context_extractor.extract_context_material()
        │
        ├─ TXT/MD ──────────────► text
        ├─ 图片 ────────────────► document_ocr.ocr_image_bytes()
        └─ PDF
              ├─ pypdf 有字 ───► text
              └─ 无字 ─────────► pdf_render.pdf_pages_to_png_bytes()
                                    └─► document_ocr (per page)
```

关键文件：

- `backend/app/services/document_ocr.py` — DashScope `qwen-vl-ocr` + mock
- `backend/app/services/pdf_render.py` — PyMuPDF 渲染 PDF 页
- `backend/app/services/context_extractor.py` — 统一解析入口

## 配置

`.env`（Key 可与 ASR/LLM 共用）：

```env
MOCK_MODE=false
OCR_API_KEY=sk-你的百炼密钥
OCR_MODEL=qwen-vl-ocr-2025-11-20
```

健康检查 `GET /api/health` 返回 `ocr_configured`、`ocr_model`。

## 测试方式

1. 上传**图片型菜单 PDF** → 应成功加载，`extraction_method` 为 `ocr`
2. 上传菜单 **PNG/JPG 照片** → 同上
3. 上传普通 TXT → `extraction_method` 为 `text`
4. 顶栏显示 `OCR:通义 (...)` 或 `OCR:MOCK`
5. `pytest tests/test_context_extractor.py tests/test_document_ocr.py` 通过

## PR 栈

```text
PR-04c-a  上传 + 文本层解析
PR-04c-b  材料驱动子情景
PR-04d    OCR 解析增强（本文档）
PR-04e    PPTX 解析（待定）
```
