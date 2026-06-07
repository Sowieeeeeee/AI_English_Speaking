# PR-05d：生动教学 + 语音友好回复 + 上传容量提升

## 一、生动教学 & 语音友好回复

### 问题

复盘示例：

```text
Prof: … specifically, $ p_k g_{kk} \geq \bar{\gamma}_k ( … ) $, which is affine in $p$.
```

1. **TTS 读出 “dollar”**：CosyVoice / 浏览器朗读把 `$` 当普通字符念出来。
2. **讲解偏干**：直接给结论和公式，缺少动机、思路与比喻。

### 根因

| 环节 | 现状 |
|------|------|
| LLM prompt | 未禁止 LaTeX；学术场景易输出 `$…$` |
| TTS | 对 `assistant_reply` 原文合成，无清洗 |
| 风格 | `max 35 words`、偏短问答，不适合「老师带思路」 |

### 方案

#### 1. 教学风格（`teaching_style.txt`）

> **后续 PR-05f** 将收窄为 **仅 `custom` 场景** 注入；默认 15–25 词 + 解释轮 40 词，见 `pr-05f-custom-elicitation.md`。  
> 下列为 PR-05d 初版行为（全局注入）：

注入 system prompt（05d 为全场景；05f 改为仅 custom）：

- 先点明 **为什么问这个问题**（动机）
- 用 **一两句思路 / 比喻** 帮助理解
- **只在必要时** 用口语描述关系，不用 LaTeX
- 禁止：`$`、`$$`、`\frac`、markdown 公式块
- 口语化长度：约 2–4 句，≤ 60 词（仍适合朗读）

#### 2. 语音清洗（`spoken_text.py`）

LLM 返回后统一 `sanitize_for_speech()`：

- 去掉 `$…$` / `$$…$$`
- 剥离常见 LaTeX 命令与 `_{}`、`^`
- 压缩空白

用于：**存会话、API 返回、TTS 合成**（同一条干净文本）。

> **后续 PR-05i** 扩展清洗：Markdown `*`、Unicode 希腊字母（φ₁）、`P(A|B)` 等 → 见 `pr-05i-speech-friendly-formulas.md`。

#### 3. LLM 参数

- `max_tokens` 100 → 180，容纳稍长的教学句

---

## 二、上传与材料注入容量提升

长讲义、扫描 PDF 在 PR-04c/d 默认上限下容易「能上传但对话用不上后半段」。本 PR 统一抬高限制，并集中到 `upload_limits.py`。

### 限制对比

| 常量 | PR-04c/d | PR-05d |
|------|----------|--------|
| `MAX_FILE_BYTES` | 5 MB | **10 MB** |
| `MAX_CONTEXT_CHARS`（注入 LLM excerpt） | 3,500 | **8,000** |
| `PREVIEW_CHARS`（API 摘要预览） | 120 | **240** |
| `MAX_OCR_PAGES`（扫描 PDF OCR） | 5 页 | **10 页** |
| `SCENE_OPENING_EXCERPT_CHARS`（实时开场） | 1,200 | **4,000** |
| `CONTEXT_SCENE_EXCERPT_CHARS`（子情景推导） | 2,000 | **5,000** |

### 行为说明

```text
上传文件 (≤10 MB)
    │
    ├─ TXT/MD ──► 全文解码
    ├─ PDF 文字层 ──► 全部页提取
    └─ PDF/图片扫描 ──► 最多 10 页 OCR
            │
            ▼
    excerpt 截断至 8,000 字 → session_store.context_material
            │
            ├─► 多轮对话 LLM（完整 excerpt）
            ├─► 子情景推导（前 5,000 字）
            └─► 实时开场（前 4,000 字）
```

- **右侧原文件预览**（PR-05c）：仍由浏览器本地展示，不受服务端 excerpt 截断影响。
- **代价**：更大扫描 PDF 上传与 OCR 更慢；8,000 字 excerpt 略增 LLM token 消耗。

### 关键文件

`backend/app/core/upload_limits.py` — 单一配置源；以下模块从此 import：

- `context_extractor.py` — 文件大小校验、excerpt 截断
- `pdf_render.py` — OCR 页数上限
- `scene_opening.py` / `context_scene.py` — 分段 excerpt 上限

---

## 关键文件（汇总）

| 能力 | 文件 |
|------|------|
| 教学风格 | `backend/app/prompts/teaching_style.txt` |
| 语音清洗 | `backend/app/services/spoken_text.py` |
| LLM 集成 | `backend/app/services/llm.py` |
| 开场 TTS | `backend/app/api/session.py` |
| 场景语气 | `backend/app/prompts/custom.txt`, `meeting.txt` |
| 上传上限 | `backend/app/core/upload_limits.py` |

## 测试

```bash
pytest tests/test_spoken_text.py tests/test_llm.py tests/test_upload_limits.py tests/test_context_extractor.py -q
```

- LaTeX 清洗：`$ p_k g_{kk} $` → 无 `$`，可读英文
- 上传上限：`MAX_FILE_MB == 10`，`MAX_CONTEXT_CHARS == 8000`
- mock LLM / extractor 回归通过

## PR 栈

```text
PR-05c  附件右侧参考面板
PR-05d  生动教学 + 语音友好 + 上传容量    ← 本文档
PR-05f  自定义引导式短回复（见 `pr-05f-custom-elicitation.md`）
PR-05e  体感速度优化（见 `pr-05e-latency-optimization.md`）
PR-05g  模板 / 历史保存（可选）
```
