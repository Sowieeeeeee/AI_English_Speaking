# PR-05e：体感速度优化（管线与模型）

## 产品目标

缩短 **「用户说完 → 听到 AI 读完」** 的等待时间，尤其在 **custom + 上传资料** 路径下。  
**不改变** custom 默认 **自动 TTS 朗读**（与 PR-05f 一致）。

## 问题与数据依据

百炼监控（参考实测）：

| 模型 | 平均耗时 | 触发环节 |
|------|----------|----------|
| qwen2-asr-flash | ~0.3s | 每轮 `POST /api/dialogue` |
| qwen-plus | ~2.7s | 每轮 LLM + 开场 LLM |
| cosyvoice-v3-flash | ~7.3s | 每轮 AI 回复 TTS |

单轮体感约 **10–15s**，其中 **TTS 占比最高**；LLM 在 custom 路径因 **8000 字 excerpt 每轮重复注入** 往往慢于监控均值。

```text
用户松开录音
  → ASR     ~0.3s
  → LLM     ~3–5s   （大 system prompt）
  → TTS     ~5–8s   （回复越长越慢；05f 缩短后可下降）
```

## 与 PR-05f 的关系

| PR | 职责 |
|----|------|
| **PR-05f** | custom 对话策略：短回复、多提问；必要时单轮 40 词解释 → **缩短 TTS 时长** |
| **PR-05e** | 工程层：少传材料、对话用更快模型、开场减负 → **缩短 LLM 与 Start 等待** |

建议实现顺序：**先 05f（短回复）再 05e（管线）**，或同一分支连续提交。

## 方案

### 1. 对话 LLM 与场景 LLM 分流（P0）

| 用途 | 当前 | PR-05e |
|------|------|--------|
| 多轮 `reply_in_scenario` | `LLM_MODEL`（常为 qwen-plus） | **`LLM_DIALOGUE_MODEL`**，默认 `qwen-turbo` |
| 开场 `custom_scene` / `scene_opening` / `context_scene` | 同上 | **`LLM_SCENE_MODEL`**，默认 `qwen-plus`（质量优先） |

`.env.example` 新增可选字段；未配置时对话走 turbo、场景走 plus（或均回退 `LLM_MODEL`）。

### 2. 材料 excerpt 按轮瘦身（P0）

**现状：** 每轮 `_build_messages` 在 system 中附带完整 `context_material.excerpt`（最多 8000 字）。

**PR-05e：**

```text
session start
  → 解析文件，存 full excerpt + 可选 summary（首包 LLM 或规则截取前 N 字）

每轮 dialogue（custom / 有上传）
  → system 注入 summary 或 excerpt 前 1500–2000 字
  → 完整 excerpt 仍存 session，供右侧预览 / 未来检索扩展
```

可选进阶（本 PR 可不做）：用户问题命中关键词时再追加 excerpt 片段（轻量 RAG）。

### 3. 开场 LLM 减负（P1）

**custom + 上传：**

- `custom_scene.generate_from_description` 的 user prompt 中 excerpt 改为 **摘要长度**（与第 2 点共用 `summary`），不全量 8000 字
- `max_tokens` 保持或略降（开场 JSON 不需要 400 token 上限）

**固定场景 + 上传：**

- `context_scene` 推导与 `scene_opening` 已分段截断（5000 / 4000）；保持不变，仅监控是否可并行

### 4. TTS 策略（P1，custom 默认不变）

- **custom：保持每轮自动 TTS**（产品已定）
- 固定场景：可选后续 PR 增加「静音模式」开关；**不在 05e 范围**

依赖 PR-05f 缩短回复后，TTS 耗时自然下降（7s → 约 3–5s 量级，视词数而定）。

### 5. 可观测性（P2）

- `DialogueResponse` 可选增加 `latency_ms` 分解：`asr_ms` / `llm_ms` / `tts_ms`（仅开发调试或 health 页）
- 或后端 log 一行 timing，便于对照百炼监控

## 关键文件（规划）

| 文件 | 变更 |
|------|------|
| `backend/app/config.py` | `llm_dialogue_model` / `llm_scene_model` |
| `backend/app/services/llm.py` | 对话用 dialogue model |
| `backend/app/services/custom_scene.py` 等 | 场景生成用 scene model |
| `backend/app/services/llm.py` | `_context_material_block` 支持 summary / 截断策略 |
| `backend/app/core/upload_limits.py` 或新模块 | `DIALOGUE_EXCERPT_CHARS` 常量 |
| `session_store` / `context_extractor` | 存 `excerpt_summary` 可选字段 |

## 验收标准

1. custom + 上传，**第 2 轮起** dialogue 端到端（ASR+LLM+TTS）较当前缩短 **≥30%**（同回复长度下主要验 LLM；配合 05f 后验总时长）
2. 对话 LLM 请求 `model` 为 `qwen-turbo`（或配置的 dialogue model）
3. 多轮 system prompt 中 excerpt 不超过约定上限（如 2000 字）
4. custom 仍 **自动播放** TTS
5. `pytest` 通过；可选新增 excerpt 截断与 model 分流单测

## 测试方式

1. custom + PDF 讲义 → 开始练习 → 连续 3 轮对话，对比浏览器 Network / 可选 latency 字段
2. 百炼监控：对话调用计入 turbo，开场计入 plus
3. 右侧资料面板仍显示完整本地文件（PR-05c 不受影响）

## PR 栈

```text
PR-05d  生动教学 + 语音 + 上传容量
PR-05f  自定义引导式短回复（先做或并行）
PR-05e  体感速度优化              ← 本文档
PR-05h  多页材料结构化 + 提问引用（见 `pr-05h-structured-material.md`）
PR-05g  模板 / 历史保存（可选）
```
