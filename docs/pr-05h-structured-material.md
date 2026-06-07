# PR-05h：多页材料结构化存储（按页 + 标题/小节）

## 产品目标

用户上传**多页 PDF**（及长文本材料）后，系统在服务端**结构化存储**内容，使 AI 在提问时能**口头引用位置**，例如：

> *"On page 4, under **Modulation Basics**, how would you explain the trade-off in your own words?"*

本 PR **不包含**右侧 PDF 预览面板的页码跳转或高亮联动（PR-05c 仍只做本地原文件预览）。

## 现状（PR-05e 之后）

| 环节 | 行为 | 问题 |
|------|------|------|
| PDF 文字层提取 | 各页文本 `\n\n` 拼成一段，**无页码** | AI 无法说「第几页」 |
| OCR PDF | 最多前 10 页 OCR，仍是一段纯文本 | 同上 |
| `context_material` | `excerpt` + `excerpt_summary`（扁平） | 无 `pages[]`、无 `sections[]` |
| 对话注入 | 约 2000 字 excerpt | 多页讲义后面章节进不了上下文 |
| Prompt | 「用材料提问」 | 未要求引用页码/小节标题 |

## 与相邻 PR 的关系

| PR | 关系 |
|----|------|
| PR-05c | 右侧仍预览**完整本地 PDF**；本 PR 不改前端预览逻辑 |
| PR-05e | `excerpt_summary` 瘦身保留；本 PR 用 **outline + 按页索引** 替代「盲截断」 |
| PR-05f | custom 短回复不变；引用位置占用词数，需在 prompt 中约束格式 |
| PR-05g | 结构化 `context_material` 可一并持久化到历史（可选衔接） |

建议实现顺序：**在 PR-05e/05f 合并分支之后**做本 PR。

---

## 方案概览

```text
上传 PDF/长文本
  → 按页提取文本（文字层 or OCR，沿用 10 页 OCR 上限）
  → 写入 pages[]
  → 识别 sections[]（规则 + 可选一次 scene LLM 目录）
  → 生成紧凑 outline_text（注入对话）
  → 保留扁平 excerpt（兼容旧逻辑 / 右侧面板文案）

每轮 dialogue
  → system 注入 outline_text + 相关页片段（非全文 8000 字）
  → prompt 要求提问时引用「page N · section title」
```

---

## 1. 结构化存储模型（P0）

在 `context_material` 中**新增字段**（向后兼容：无则按旧 `excerpt` 路径）：

```json
{
  "structure_version": 1,
  "page_count": 12,
  "pages": [
    { "page": 1, "text": "...", "char_count": 412 },
    { "page": 2, "text": "...", "char_count": 389 }
  ],
  "sections": [
    {
      "id": "s1",
      "title": "Introduction to SINR",
      "page_start": 1,
      "page_end": 2,
      "level": 1,
      "preview": "SINR measures useful signal relative to..."
    },
    {
      "id": "s2",
      "title": "Modulation Basics",
      "page_start": 3,
      "page_end": 5,
      "level": 2,
      "preview": "QAM maps bits to constellation..."
    }
  ],
  "outline_text": "p.1–2 · Introduction to SINR\np.3–5 · Modulation Basics\np.6–8 · Convex Optimization",
  "excerpt": "...",
  "excerpt_summary": "..."
}
```

### 字段说明

| 字段 | 用途 |
|------|------|
| `pages[]` | 权威按页原文；对话按需取 1–2 页片段 |
| `sections[]` | 标题、起止页、层级、短 preview |
| `outline_text` | 紧凑目录，**默认注入 LLM**（控制 token） |
| `excerpt` | 保留：全量扁平文本（≤8000 字），兼容与调试 |
| `structure_version` | 后续 schema 演进 |

### 非 PDF 材料

| 类型 | 处理 |
|------|------|
| `.txt` / `.md` | 单页 `page: 1`，或按 `#` / `##` 标题切 `sections`（P1） |
| 单张图片 | `page_count: 1`，无小节 |
| 菜单/简历 | 可有 `sections`（如 "Experience", "Appetizers"）但页码恒为 1 |

---

## 2. 按页保留文本（P0）

### 2.1 有文字层 PDF

改造 `context_extractor._extract_pdf_text_layer`：

```python
def _extract_pdf_pages(data: bytes) -> list[dict]:
    reader = PdfReader(...)
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append({"page": i, "text": text, "char_count": len(text)})
    return pages
```

- **不限制页数**用于 `pages[]` 存储（仍受 10MB 文件与总字符预算约束）
- 扁平 `excerpt` 仍由 `pages` 拼接后 `_truncate(..., MAX_CONTEXT_CHARS)`

### 2.2 扫描版 PDF（OCR）

改造 `_ocr_pdf_pages` / `pdf_render`：

- 每页 OCR 结果单独写入 `pages[]`（已有逐页渲染，仅缺结构化落库）
- 仍遵守 `MAX_OCR_PAGES = 10`；`page_count` 为 PDF 总页数，`pages` 仅含已 OCR 页

### 2.3 页码标注的扁平 fallback

生成 `excerpt` 时可选前缀：

```text
--- Page 1 ---
...

--- Page 2 ---
...
```

便于无 `structure_version` 时的弱引用（P0 建议开启）。

---

## 3. 识别标题 / 小节（P0 规则 + P1 可选 LLM）

### 3.1 规则层（P0，无额外 API 调用）

新建 `backend/app/services/material_structure.py`：

**输入：** `pages[]`  
**输出：** `sections[]` + `outline_text`

启发式（按优先级）：

1. **行首编号标题**：`^\d+(\.\d+)*\s+.+`、`^Chapter\s+\d+`、`^第[一二三四五六七八九十\d]+`
2. **Markdown 标题**（txt/md）：`^#{1,3}\s+`
3. **短行 + 下一行正文**：单行 ≤80 字符、无句号结尾、下一行较长 → 候选标题
4. **全大写短行**（英文讲义常见）

每条 section 记录：

- `title`：清洗后的标题文本
- `page_start` / `page_end`：由出现页推断
- `level`：由编号深度或 `#` 数量
- `preview`：该节首段前 120–200 字符

合并相邻同页、去重；无命中时整份材料一个 section：`"Document"`，`page_start: 1`。

### 3.2 LLM 目录精炼（P1，可选）

当 `page_count >= 3` 且规则层 section < 2 时，**上传时**调用一次 `LLM_SCENE_MODEL`：

- **输入**：每页前 200 字 + 页码（≤10 页，与 OCR 上限一致）
- **输出**：JSON `sections[{title, page_start, page_end, level}]`
- **失败回退**：仅用规则层结果

不在每轮 dialogue 调用，避免延迟。

---

## 4. 对话时引用位置（P0）

### 4.1 注入策略（替代纯 excerpt 截断）

`llm._context_material_block` 改造：

```text
Material outline:
p.1–2 · Introduction to SINR
p.3–5 · Modulation Basics
...

Relevant excerpt (pages 3–4, section "Modulation Basics"):
[最多 DIALOGUE_EXCERPT_CHARS 字]
```

**选页逻辑（P0 轻量）**：

- 首轮：outline + section[0] 的 `preview` 或第 1 页
- 后续轮：根据上一轮 assistant 提到的 section / 轮询下一 section（简单状态 `last_section_id` 存 session，P1）
- 用户 transcript 含关键词 → 在 `sections[].title` / `pages[].text` 中匹配后注入对应页（P1 关键词命中）

与 PR-05e 的 `dialogue_excerpt()` 关系：**有 structure 时优先 outline + 目标页片段**；无 structure 时走旧逻辑。

### 4.2 Prompt 增补

**`prompts/context_reference.txt`**（及 custom / meeting 等带材料场景）增加：

```text
When the uploaded material has page/section structure, ground your questions in specific locations.
Prefer: "On page N, under [Section Title], ..." then ask one short question.
Do not invent page numbers or section titles not in the outline.
Keep within PR-05f word limits for custom scenario.
```

**`prompts/custom.txt`** 追加一句（custom 优先练口语 + 指路）：

```text
If an outline is provided, cite page and section when asking—e.g. "On page 4, under Modulation Basics, what would you say?"
```

### 4.3 语音输出

- 页码/标题用**口语英文**（*"On page four, under Modulation Basics..."*）
- 仍走 `spoken_text.sanitize_for_speech`（无 LaTeX）

---

## 5. API 与 Session（P0）

### 5.1 `SessionStartResponse`

可选新增（供调试 / 未来 UI，**本 PR 不要求右侧面板展示**）：

| 字段 | 说明 |
|------|------|
| `context_page_count` | 总页数 |
| `context_outline` | `outline_text` 或 sections 摘要 |
| `context_has_structure` | bool |

### 5.2 向后兼容

- 旧 session / 无 PDF：无 `pages` 字段，LLM 路径不变
- `context_excerpt` 响应字段保留（扁平全文给参考面板用，PR-05c 前端可继续显示提取文本或本地 PDF）

---

## 6. 限制与边界

| 项 | 策略 |
|----|------|
| OCR 页数 | 仍 **10 页**；`outline` 可标注「仅前 10 页已识别」 |
| 总字符 | `excerpt` ≤8000；单页 text 可截断至合理上限（如 3000/页） |
| 双栏 PDF | pypdf 顺序可能乱；P1 可考虑 pymupdf 块级提取 |
| 标题误识别 | 规则层允许噪音；LLM 目录为可选精炼 |
| 右侧面板联动 | **明确不做**（用户要求） |

---

## 7. 关键文件（规划）

| 文件 | 变更 |
|------|------|
| `backend/app/services/material_structure.py` | **新建**：pages → sections → outline |
| `backend/app/services/context_extractor.py` | 按页提取；写入 structure 字段 |
| `backend/app/services/pdf_render.py` | OCR 路径返回页码对齐 |
| `backend/app/core/context_excerpt.py` | `dialogue_excerpt_structured(material, hint?)` |
| `backend/app/services/llm.py` | 注入 outline + 页片段 |
| `backend/app/prompts/context_*.txt` | 引用位置指令 |
| `backend/app/models/schemas.py` | 可选响应字段 |
| `backend/app/api/session.py` | 透传 structure 元数据 |
| `tests/test_material_structure.py` | **新建** |
| `tests/fixtures/` | 多样式 PDF/txt 样例 |

---

## 8. 验收标准

1. 上传 **12 页文字层 PDF** → `context_material.pages` 长度 = 12，每页含 `page` 与 `text`
2. `sections` 至少识别出 **2 个**可见章节（样例讲义），或回退为单节 `Document`
3. `outline_text` 非空且含 `p.N` 与标题
4. custom 多轮对话中，**≥50%** 样本提问含可核对页码/标题（与 outline 一致，人工抽 6 轮）
5. 扫描 PDF（>10 页）→ 仅前 10 页进 `pages`，`page_count` 反映真实总页数（若可读取）
6. 无 structure 的旧路径 / TXT 短文件 → 行为与 PR-05e 一致，`pytest` 全通过
7. **不**改动右侧 PDF blob 预览行为

---

## 9. 测试方式

1. 准备 3 份 fixture：论文章节 PDF、扫描讲义前 10 页、无标题纯段落 PDF
2. `POST /api/session/start` + 上传 → 检查响应 `context_has_structure` / 内部 dict
3. custom 模式连续提问 3 轮 → 听/看 AI 是否说 *"On page X, under Y"*
4. 单元测试：`material_structure.build_sections(pages)` 对固定输入快照

---

## 10. 实现分期（建议）

```text
PR-05h-a  按页 pages[] + excerpt 页码标注 + 存储
PR-05h-b  规则层 sections + outline_text
PR-05h-c  llm 注入 + prompt 引用位置
PR-05h-d  （可选）上传时 LLM 目录精炼 + 关键词选页
```

可在一个分支 `feat/pr-05h-structured-material` 内分 commit 完成 a→c；d 可并入或后续小 PR。

---

## PR 栈

```text
PR-05d  生动教学 + 语音 + 上传容量
PR-05f  自定义引导式短回复
PR-05e  体感速度优化
PR-05h  多页材料结构化（按页 + 标题 + 提问引用）  ← 本文档
PR-05i  语音友好公式与符号（见 `pr-05i-speech-friendly-formulas.md`）
PR-05g  模板 / 历史保存（可选）
PR-04e  PPTX 解析（独立）
```
