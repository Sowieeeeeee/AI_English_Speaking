# PR-05b：自定义场景 + 可选资料上传

## 产品目标

在 **PR-05** 自定义场景（用户描述驱动）基础上，支持 **可选上传参考资料**，与固定场景的 PR-04c/d 解析能力对齐。

用户可同时提供：
- **场景描述**（必填）— 定义练习情境框架
- **上传文件**（可选）— 为对话提供具体细节（菜单、讲义、简历等）

## 与 PR-05 / PR-04c 的区别

| | PR-05 | PR-05b | PR-04c（固定场景） |
|---|-------|--------|-------------------|
| 场景框架 | 用户描述 | 用户描述 | catalog 固定 |
| 上传资料 | 不支持 | 可选，通用类型 | 按场景类型（简历/菜单/会议） |
| 子情景推导 | `custom_scene` | 描述 **+** 资料 excerpt | `context_scene` 顶替随机子情景 |

**优先级**：用户描述定情境与角色；上传资料补充事实细节，注入 LLM 多轮与开场生成。

## 用户流程

1. 选择 **Custom Scenario**
2. 填写场景描述（必填）
3. （可选）上传 TXT / PDF / 图片 — 扫描件走 PR-04d OCR
4. 选模式 → 开始练习
5. 情景卡片 / 系统消息显示描述 +「Loaded reference material: …」

## 实现思路

```text
POST /api/session/start  scenario_id=custom
        │
        ├─ custom_scene_description (required)
        ├─ context_file (optional)
        │
        ▼
  context_extractor.extract_context_material("custom", file)
        │
        ▼
  custom_scene.generate_from_description(desc, context_material=...)
        │
        ▼
  session_store.scene_context + context_material
        │
        └─► llm.reply_in_scenario("custom", ..., scene_context, context_material)
```

## API

在 PR-05 字段基础上，`custom` 场景支持 `context_file`（与固定场景相同 multipart 字段）。

`GET /api/scenarios` 中 `custom` 返回 `context_upload`：

| 字段 | 值 |
|------|-----|
| `context_type` | `reference` |
| `label` | Reference material |
| `accept` | `.txt,.md,.pdf,.png,.jpg,.jpeg,.webp` |

## 关键文件

- `backend/app/core/context_types.py` — `custom` 上传规格
- `backend/app/services/custom_scene.py` — 描述 + 资料合并生成
- `backend/app/prompts/context_reference.txt` — 多轮 LLM 注入提示
- `backend/app/api/session.py` — custom 分支解析上传
- `frontend/js/app.js` — 自定义场景显示上传区

## 测试方式

1. 自定义 + 仅描述 → 与 PR-05 相同
2. 自定义 + 上传 TXT/PDF → `context_loaded=true`，`extraction_method` 正确
3. 对话应引用上传资料中的具体信息（有 Key 时）
4. `pytest tests/test_custom_scene.py tests/test_session.py` 通过

## PR 栈

```text
PR-05   自定义场景（描述）
PR-05b  自定义场景 + 可选资料    ← 本文档
PR-05c  附件内容右侧参考面板（见 `pr-05c-context-material-panel.md`）
PR-05d  生动教学 + 语音友好 + 上传容量（见 `pr-05d-vivid-teacher-spoken-replies.md`）
PR-05f  自定义引导式短回复（见 `pr-05f-custom-elicitation.md`）
PR-05e  体感速度优化（见 `pr-05e-latency-optimization.md`）
PR-05g  模板 / 历史保存（可选）
```
