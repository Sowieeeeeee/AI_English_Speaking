# PR-05f：自定义场景引导式短回复

## 产品目标

在 **custom（用户自定义）** 模式下，以 **练口语** 为主：

- AI **少说、多问**，把说话时间留给用户
- 默认 **短回复 + 引导性问题**，而非长篇讲解
- **默认自动 TTS** 朗读（不变）
- 当用户 **明确追问**「为什么 / why / what does … mean / 什么意思」时，**允许单轮放宽到约 40 词** 做一次性解释（仍无 LaTeX，走 PR-05d `spoken_text` 清洗）

同时将 **PR-05d 的生动教学 prompt 范围收窄为仅 custom 生效**，固定三场景恢复简洁服务式对话风格。

## 问题

PR-05d 全局注入 `teaching_style.txt`（40–60 词、动机+比喻），导致：

- custom 学术研讨中 AI **讲太多**，用户开口变少
- 回复变长 → **TTS ~7s** 进一步拉长体感
- interview / ordering / meeting 也被拉长，与场景目标不符

## 对话策略（产品规则）

### 默认轮（用户未明确求解释）

| 项 | 规则 |
|----|------|
| 长度 | **1–2 句，约 15–25 词** |
| 结构 | 简短回应 + **至少一个开放问句** 引导用户继续说 |
| 禁止 | 长段讲义、连续多轮堆解释、LaTeX/`$` |
| 示例 | *"Good point about SINR. What trade-off do you see when you raise transmit power?"* |

### 解释轮（用户明确求「为什么 / 什么意思」）

触发意图（ASR 转写匹配，中英均可）：

- `why` / `why is` / `why does`
- `what does … mean` / `what do you mean`
- `什么意思` / `为什么` / `怎么理解`

| 项 | 规则 |
|----|------|
| 长度 | **单轮放宽至约 40 词**（约 2–3 句） |
| 内容 | 可含动机、一句比喻或直觉；仍 **口语、无公式符号** |
| 下一轮 | 自动回到默认短回复 + 提问模式 |
| 示例 | *"We care about SINR because it tells you how much useful signal survives interference and noise. Think of it like hearing one voice in a noisy room. How would you improve that ratio in your scenario?"* |

## Prompt 架构调整

### 1. `teaching_style.txt` 仅注入 custom

**现状（PR-05d）：** `llm._build_messages` 对所有 `scenario_id` 追加 `teaching_style.txt`。

**PR-05f：**

```text
if scenario_id == "custom":
    system += teaching_style.txt   # 生动教学，但配合下方 elicitation 规则
else:
    # 不注入 teaching_style
```

固定场景继续仅用 `prompts/interview.txt` 等原有短回复规范。

### 2. 重写 `prompts/custom.txt`（多轮对话）

核心指令：

- You are a **discussion facilitator**, not a lecturer
- Default: **15–25 words**, end with a question that requires the learner to speak
- Only when the learner **explicitly asks why/meaning**: up to **40 words**, one analogy max, then a question
- Use uploaded material as **question fuel**, not as a script to recite
- Never monologue across turns

### 3. 新增 `prompts/teaching_style.txt` 修订（仅 custom 用）

在 PR-05d 基础上调整：

- 删除「默认 40–60 词」→ 改为 **默认 15–25 词；解释轮最多 40 词**
- 保留：无 LaTeX、口语、动机/比喻 **仅在解释轮**
- 保留：生动、鼓励语气

### 4. `prompts/custom_scene.txt`（开场生成，start 时）

与多轮分离：

- `opening_reply`：**1–2 句短邀请**（≤25 词），例如 *"Thanks for joining. What part of the material would you like to explore first?"*
- 环境描写仍在 `setting` / 屏幕卡片，不塞进 opening TTS 长段

### 5. LLM 参数（仅 custom 多轮）

| 参数 | PR-05d | PR-05f |
|------|--------|--------|
| `max_tokens`（`reply_in_scenario` + custom） | 180 | **80**（解释轮由 prompt 约束，非 token 硬顶 180） |
| `temperature` | 0.55 | 0.5–0.6（可微调） |

固定场景 `max_tokens` 可恢复 **100** 或保持 180 视面试/点餐需要。

### 6. 解释轮检测（实现选项）

| 方案 | 说明 |
|------|------|
| **A. 纯 prompt** | 在 system 中写清规则，由 LLM 判断（简单，偶发误判） |
| **B. 轻量规则** | 最后一句 user 转写匹配关键词 → system 追加 `EXPLANATION_MODE: one turn, max 40 words`（推荐） |

PR-05f 推荐 **B + prompt** 双保险。

### 7. TTS

- **custom 默认自动朗读**（`dialogue.py` → `tts.synthesize` 不变）
- 短回复为主后，TTS 时长预期 **~3–5s/轮**

### 8. 与 PR-05d 的衔接

| PR-05d 能力 | PR-05f 处理 |
|-------------|-------------|
| `spoken_text.sanitize_for_speech` | **保留**，全场景 |
| `teaching_style` 全局注入 | **改为仅 custom** |
| 上传 10MB / 8000 excerpt | 保留；瘦身由 **PR-05e** 负责 |
| `meeting.txt` 长讲解倾向 | 回退为 PR-05d 之前的短句风格（若已改长） |

## 关键文件（规划）

| 文件 | 变更 |
|------|------|
| `backend/app/services/llm.py` | custom 才加载 `teaching_style`；custom `max_tokens=80`；解释轮 flag |
| `backend/app/prompts/custom.txt` | 引导式短回复 + 解释轮例外 |
| `backend/app/prompts/teaching_style.txt` | 默认短、解释轮 40 词 |
| `backend/app/prompts/custom_scene.txt` | 短 opening |
| `backend/app/prompts/meeting.txt` 等 | 恢复简洁（非 custom 不受 teaching_style 影响） |
| `frontend`（可选） | custom 场景 hint 文案：*AI asks short questions—you do most of the talking* |

## 验收标准

1. custom 默认轮：回复 **≤25 词** 且含 **≥1 问句**（抽 10 轮样本 ≥80% 满足）
2. 用户说 *"Why is this convex?"* → 单轮可达 **≤40 词** 解释 + 问句；下一轮恢复短回复
3. 固定场景 **不** 注入 `teaching_style`，回复长度与 PR-05 时期相当
4. custom **自动 TTS** 仍开启
5. 无 `$` / LaTeX 进入 TTS（`spoken_text` 仍生效）
6. `pytest` + 可选 `test_custom_elicitation` mock 用例

## 测试方式

1. custom + 上传研讨会 PDF → 默认追问应短；连续 3 轮用户应多说话
2. 说 *"What does SINR mean?"* → 单轮解释 ≤40 词，然后引导用户举例
3. 切换 interview → 确认无长段教学腔
4. 对比百炼：custom 对话 LLM 输出 token 数下降

## PR 栈

```text
PR-05d  生动教学 + 语音 + 上传容量（teaching_style 全局 ← 由 05f 收窄）
PR-05f  自定义引导式短回复              ← 本文档
PR-05e  体感速度优化
PR-05h  多页材料结构化 + 提问引用位置（见 `pr-05h-structured-material.md`）
PR-05g  模板 / 历史保存（可选）
```

## 实现顺序建议

```text
1. teaching_style 仅 custom + 重写 custom.txt / teaching_style.txt
2. 解释轮关键词检测 + max_tokens 分流
3. custom_scene 短 opening
4. 固定场景 prompt 回退验证
5. 再接 PR-05e 管线优化
```
