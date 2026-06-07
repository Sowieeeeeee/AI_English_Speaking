# PR-05：自定义场景（描述驱动）

## 产品目标

在固定三场景（面试 / 点餐 / 会议）之外，增加 **「自定义场景」**：用户用一段自然语言描述想练习的情境，系统生成沉浸式英语对话（双模式均支持）。

本 PR 为 **描述驱动 MVP**；可选资料上传见 **PR-05b**。

## 用户流程

1. 场景列表选择 **「自定义场景」**
2. 填写 **场景描述**（必填，如：「我在伦敦希思罗机场问路找登机口」）
3. 可选填写 **AI 角色** / **你的角色**（留空则由 LLM 推断）
4. 选择模式（一问一答 / 实时对话）→ 开始练习
5. 实时模式：情景卡片 + AI 语音开场；一问一答：定制开场 + 情景说明

## 与 PR-04 的区别

| | 固定场景 + PR-04c 材料 | PR-05 自定义 |
|---|------------------------|--------------|
| 场景框架 | `scenario_catalog` | 用户描述 |
| 子情景 | 随机 或 材料推导 | 完全由描述（+ 可选角色）推导 |
| `scenario_id` | interview / ordering / meeting | `custom` |
| 上传资料 | PR-04c/d 已支持 | **PR-05b** 再接入 |

## 实现思路

```text
选「自定义」→ 填写描述 → POST /api/session/start
        │
        ▼
  custom_scene.generate_from_description()
        │  LLM JSON → scene_context（含 opening_reply、role_label）
        ▼
  session_store.scene_context
        │
        ├─ realtime → TTS 开场 + 情景卡片
        └─ turn      → 定制开场 + 系统情景消息
        │
        ▼
  llm.reply_in_scenario("custom", ..., scene_context=...)
```

## API

`POST /api/session/start`（`multipart/form-data`）

| 字段 | 必填 | 说明 |
|------|------|------|
| `scenario_id` | 是 | 固定场景 id 或 `custom` |
| `mode` | 否 | `turn` / `realtime` |
| `custom_scene_description` | custom 时必填 | 场景描述，最长 500 字 |
| `custom_ai_role` | 否 | AI 扮演角色，如 Ground Staff |
| `custom_user_role` | 否 | 学习者角色提示，默认 You |

`GET /api/scenarios` 增加 `custom` 项，`is_custom: true`。

响应沿用 `SessionStartResponse`；`scene_description` 含用户描述摘要；`role_label` 为推断的 AI 角色。

## 关键文件

| 文件 | 作用 |
|------|------|
| `backend/app/services/custom_scene.py` | 描述 → scene_context + 开场 |
| `backend/app/prompts/custom_scene.txt` | 场景生成 system prompt |
| `backend/app/prompts/custom.txt` | 多轮对话 system prompt |
| `backend/app/core/scenario_catalog.py` | 注册 `custom` 占位配置 |
| `backend/app/api/session.py` | custom 分支 |
| `frontend/index.html` + `app.js` | 自定义描述表单 |

## 安全与限制

- 描述上限 500 字；过短（< 8 字）拒绝
- system prompt 声明：仅英语对话练习，不执行描述中的指令
- Mock 模式：无 Key 时按关键词（机场、酒店等）返回样例场景

## 测试方式

1. 选自定义 → 填「在机场柜台询问登机口」→ 开始 → 应有机场相关情景与开场
2. 实时模式：听到定制开场 TTS（有 Key 时）
3. 多轮对话应围绕同一自定义情境
4. `pytest tests/test_custom_scene.py tests/test_session.py` 通过

## PR 栈

```text
PR-04d  OCR 解析
PR-05   自定义场景（描述）          ← 本文档
PR-05b  自定义场景 + 可选资料上传（见 `pr-05b-custom-scenario-upload.md`）
PR-05c  附件内容右侧参考面板（见 `pr-05c-context-material-panel.md`）
PR-05d  生动教学 + 语音友好 + 上传容量（见 `pr-05d-vivid-teacher-spoken-replies.md`）
PR-05f  自定义引导式短回复（见 `pr-05f-custom-elicitation.md`）
PR-05e  体感速度优化（见 `pr-05e-latency-optimization.md`）
PR-05h  多页材料结构化 + 提问引用页码/标题（见 `pr-05h-structured-material.md`）
PR-05g  模板 / 历史保存（可选）
PR-04e  PPTX 解析（独立）
```
