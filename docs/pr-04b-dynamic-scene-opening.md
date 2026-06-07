# PR-04b：实时模式 LLM 动态开场 + 子情景

## 功能描述

仅在 **实时对话 (realtime)** 模式下：

- 会话开始时随机抽取子情景（如点餐：咖啡厅 / 粤菜馆 / 意大利餐厅 / 牛排馆 / 寿司吧）
- 调用 LLM 生成英语开场白 + 中文情景提示
- **环境描写**显示在情景框内（中文），**不**通过语音朗读
- 点击开始后先显示加载态；**加载完成后 AI 自动朗读**英语开场（`opening_reply` + TTS），用户再开口
- 加载/开场阶段有沉浸式提示（角色名 + 聆听引导），环境描写仅在情景框显示
- 页面展示情景卡片（不显示对话转写）
- 后续多轮对话 system prompt 注入 `scene_context`，保持同一子情景

**一问一答 (turn)** 模式仍使用 `scenario_catalog` 固定开场。

## 实现思路

```text
POST /api/session/start { mode: "realtime" }
        │
        ▼
  pick_variant(scenario_id)   ← scenario_variants.py
        │
        ▼
  scene_opening.generate_realtime_opening()  ← LLM JSON
        │
        ▼
  session_store.scene_context + TTS 开场音频
        │
        ▼
  返回 variant_id, scene_hint, opening_reply, opening_audio_base64
```

## 子情景配置

| 场景 | 子情景示例 |
|------|-----------|
| ordering | cafe, cantonese, italian, steakhouse, sushi |
| interview | tech_startup, finance, retail, remote_first |
| meeting | sprint_review, client_sync, incident_review, planning |

## 测试方式

1. 选 **模式二：实时对话** → 开始练习
2. 应看到情景卡片（中文提示 + 子场景名称）
3. 听到 LLM 生成的英语开场（有 Key 时为 CosyVoice）
4. 多轮对话应围绕同一餐馆/公司/会议类型
5. `pytest` 通过（`test_scene_opening.py`, `test_session_start_realtime_mode`）
