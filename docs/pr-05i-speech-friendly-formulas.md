# PR-05i：语音友好公式与符号（TTS 朗读修复）

## 产品目标

修复 AI 回复经 **CosyVoice TTS** 朗读时的怪读、顿读、符号朗读问题，使学术 custom 场景（PCA、条件概率等）听起来像**正常英语口语**，而不是念 `*`、`φ₁`、`P(A|B)` 等字符。

**范围：** 助手回复与开场白走 `sanitize_for_speech` 的全路径；**不**改对话按需读页/OCR（见未来 PR-05j 讨论稿）。

## 问题复盘（实测）

用户回放示例：

```text
Prof: … On page 4, under *PCA*, it says the first direction φ₁ maximizes variance *and* has length 1.
      What does "maximizing variance" mean in practice …
```

| 现象 | 根因 |
|------|------|
| PCA「左右有怪音」 | LLM 输出 Markdown 强调 `*PCA*`、`*and*`；TTS 按字面读 `*` |
| `φ₁` 读音怪异 | Unicode 希腊字母 + 下标；PR-05d 只清 `$…$` LaTeX，不处理 φ、₁ |
| 条件概率等概念读法奇怪 | 常见 `P(A\|B)`、`\|`、下标、中文术语混入；清洗与 prompt 均未覆盖 |
| 气泡与 TTS 一致地怪 | `sanitize_for_speech` 后同一字符串进 transcript + TTS（设计正确，清洗不够） |

## 与 PR-05d / 05f / 05h 的关系

| PR | 关系 |
|----|------|
| **PR-05d** | 引入 `spoken_text.py` + 禁 `$` LaTeX；**05i 扩展清洗面** |
| **PR-05f** | custom 短回复不变；符号口语化后更省 TTS 时长 |
| **PR-05h** | 材料注入带来 `φ₁` 等原文，模型易复述；05i 可选 **注入前轻量规范化** |
| **PR-05g** | 无依赖 |

建议分支：`feat/pr-05i-speech-friendly-formulas`，基于 `feat/pr-05h-structured-material`。

---

## 方案概览

```text
LLM 生成回复（仍可能带符号）
    ↓
sanitize_for_speech()  ← PR-05i 加强
    ├─ 去 Markdown 强调 (* _ `)
    ├─ Unicode 数学符号 → 英文词（φ₁ → phi one）
    ├─ 常见概率写法 → 口语（P(A|B) → probability of A given B）
    └─ 保留 PR-05d 的 $ LaTeX 清洗
    ↓
存 session / API / TTS（同一条干净英文）

并行：prompt 强化「只输出 TTS 可朗读的纯口语英文」
可选：注入 LLM 的材料 excerpt 做只读规范化（不改动存储给调试的 excerpt）
```

---

## 1. 扩展 `spoken_text.sanitize_for_speech`（P0）

文件：`backend/app/services/spoken_text.py`

### 1.1 Markdown 与标点（P0）

| 输入 | 处理后（示例） |
|------|----------------|
| `*PCA*`、`*and*` | `PCA`、`and` |
| `_emphasis_` | `emphasis` |
| `` `code` `` | `code` |
| `**bold**` | `bold` |
| 孤立反引号、成对 `*` 不匹配 | 去掉或留空格 |

实现：在 LaTeX 清洗**之后**增加 `_strip_markdown_emphasis()`，避免误伤已转换的数学片段。

### 1.2 Unicode 希腊字母与数学字母（P0）

建立小表（可扩展）：

| 符号 | 口语 |
|------|------|
| φ Φ | phi |
| θ Θ | theta |
| λ Λ | lambda |
| μ | mu |
| σ Σ | sigma |
| γ Γ | gamma |
| π Π | pi |
| α Α | alpha |
| β Β | beta |
| ∈ | in |
| ≤ ≥ ≠ | at most / at least / not equal to |

**Unicode 下标/上标数字**（`₀₁₂…`、 `⁰¹²…`）→ `0` `1` `2` 或 ` sub N`（与现有 `_k` 规则一致）。

示例：`φ₁` → `phi 1` 或 `phi sub 1`（验收时统一一种读法）。

### 1.3 条件概率与竖线表达式（P0）

规则化替换（正则 + 保守启发）：

| 模式 | 口语 |
|------|------|
| `P(A\|B)`、`P(A|B)` | `the probability of A given B` |
| `p(x\|y)` | `the probability of x given y` |
| 单独 `\|` 夹在单字母间 | ` given ` |
| `E[X]`、`E(X)` | `the expected value of X`（可选 P1） |

**注意：** 勿把英文单词内的字母误替换；仅匹配典型概率模式。

### 1.4 保留 PR-05d 行为（P0）

- `$…$` / `$$…$$` 继续剥离或转述  
- `\frac`、`\sum`、`_{}`、`^` 等 LaTeX 残留继续处理  
- 最终字符串：**无 `$`、无反斜杠命令、无未解释的 `*`**（验收）

### 1.5 开场白同样清洗（P0）

`session.py` 中 `opening_reply` 已走 `sanitize_for_speech`；05i 扩展后开场一并受益（无需 duplicate 逻辑）。

---

## 2. Prompt 强化（P0）

目标：减少模型**主动输出**难朗读符号，与清洗形成双保险。

### 2.1 全局口语规则（建议新文件 `prompts/spoken_output.txt`）

仅注入 **custom**（与 `teaching_style` 同范围），或所有场景 assistant 回复均注入（推荐 **全场景**，因 interview/ordering 也可能 TTS）：

```text
Spoken output rules (for TTS):
- Plain English words only—no Markdown (* _ `), no Unicode math symbols (φ, σ, ₁).
- Say "phi one" not φ₁; "probability of A given B" not P(A|B).
- No asterisks for emphasis. Section titles: say "PCA" not *PCA*.
```

### 2.2 更新现有 prompt

| 文件 | 增补 |
|------|------|
| `teaching_style.txt` | 明确禁止 `*` 强调、Unicode 数学符 |
| `custom.txt` | 同上 + 引用页码时标题用口语引号：`under PCA` |
| `context_reference.txt` 等 | 材料中的符号应用英文描述复述，勿逐字抄 φ₁ |

### 2.3 LLM 参数

**不提高** `max_tokens`；05i 不拉长回复。

---

## 3. 材料注入规范化（P1，可选）

问题：PR-05h 把 `pages[].text` 原样注入，模型易复述 `φ₁`。

在 `dialogue_material_excerpt` / `pages_text_for_section` **注入 LLM 前**调用：

```text
normalize_for_llm_context(text)  # 轻量：希腊字母、下标、竖线概率；不必像 TTS 那么口语
```

- **存储** `context_material.excerpt` / `pages` **不改**（保留调试与未来 UI）  
- 仅 **system prompt 注入链** 使用规范化副本  

若 P0 清洗 + prompt 已足够，P1 可延后。

---

## 4. 非范围（本 PR 不做）

| 项 | 说明 |
|----|------|
| 对话中按页再 OCR / 读 figure | 属 PR-05j（按需读页） |
| 提升 PDF OCR 公式识别率 | 上游 OCR 质量，非 TTS 清洗 |
| 浏览器 TTS 与 CosyVoice 分流清洗 | 统一后端清洗即可 |
| 中文术语自动翻译 | 仅鼓励 prompt 用英文；不引入翻译 API |
| 左侧展示清洗前后 diff | 无 UI 要求 |

---

## 5. 关键文件（规划）

| 文件 | 变更 |
|------|------|
| `backend/app/services/spoken_text.py` | 扩展 `sanitize_for_speech` + 辅助函数 |
| `backend/app/prompts/spoken_output.txt` | **新建**（可选） |
| `backend/app/prompts/teaching_style.txt` | 禁止 Markdown/Unicode 数学 |
| `backend/app/prompts/custom.txt` | 同上 |
| `backend/app/services/llm.py` | 注入 `spoken_output`（若全场景） |
| `backend/app/core/context_excerpt.py` | P1：`normalize_for_llm_context` |
| `tests/test_spoken_text.py` | 大量回归用例 |
| `tests/test_custom_elicitation.py` | 可选：消息构建含 spoken 规则 |

---

## 6. 验收标准

1. 输入含 `under *PCA*, φ₁ maximizes variance *and*` 的 LLM 原文 → `sanitize` 后 **无 `*`**，含 `phi` 与可朗读英文，TTS 试听无明显怪符号  
2. `P(Y|X)` → 含 `given` 的自然英文片段  
3. PR-05d 既有 LaTeX 用例测试 **仍通过**  
4. custom 学术场景抽 5 条真实 LLM 回复（mock 或录屏回放），**≥80%** 无 TTS 读星号/希腊字母报告  
5. `opening_reply` 含符号时同样被清洗  
6. `pytest` 全通过；`test_spoken_text.py` 新增 **≥12** 条用例  

---

## 7. 测试用例清单（`test_spoken_text.py`）

```text
- markdown_asterisk_emphasis
- markdown_underscore
- phi_unicode_subscript
- sigma_and_greek_common
- conditional_probability_pipes
- mixed_pca_page_citation_user_example
- latex_dollar_still_stripped (regression)
- plain_english_unchanged (regression)
- empty_and_whitespace (regression)
```

可选：本地 `MOCK_MODE=false` 对一条固定回复跑 TTS，人工听 30 秒（不写入 CI）。

---

## 8. 实现分期

```text
PR-05i-a  spoken_text 扩展（Markdown + Unicode + P(|)）+ 测试
PR-05i-b  prompt / spoken_output 注入
PR-05i-c  （可选）context 注入前 normalize_for_llm_context
```

单分支 1～2 个 commit 即可上线 a+b。

---

## 9. 风险与回退

| 风险 | 缓解 |
|------|------|
| 过度替换误伤正常英文 | 概率模式用严格正则；希腊字母仅单字符替换 |
| 清洗后面板文本与 PDF 不一致 | 可接受：产品优先 **听感**；excerpt 仍保留原文 |
| 条件概率句式多样 | 先覆盖 3～5 种常见模式，其余靠 prompt |

回退：仅 revert `spoken_text.py` 新规则，prompt 可保留。

---

## PR 栈

```text
PR-05d  生动教学 + $ LaTeX 清洗（基础）
PR-05f  自定义短回复
PR-05e  体感速度
PR-05h  多页材料结构化
PR-05i  语音友好公式与符号（TTS 朗读修复）  ← 本文档
PR-05j  对话按需读页 / figure（规划，可选）
PR-05g  模板 / 历史保存（可选）
PR-04e  PPTX 解析（独立）
```

---

## 10. 与 PR-05j 的边界（备忘）

| 能力 | PR-05i | PR-05j |
|------|--------|--------|
| 修好已生成回复的朗读 | ✅ | — |
| 用户说「第 x 页 figure」实时 OCR | — | ✅ |
| 减少模型从材料复制 φ₁ | 可选 P1 注入规范化 | 可重叠 |

建议 **先 05i 再 05j**：听感先稳，再加按需读页。
