# PR-04c：场景材料上传 + 材料驱动子情景

## PR-04c-a：上传与解析

在 **一问一答 (turn)** 与 **实时对话 (realtime)** 两种模式下，均可为各场景可选上传材料：

| 场景 | 材料类型 | 支持格式 |
|------|----------|----------|
| interview | 简历 | `.txt` `.md` `.pdf` |
| ordering | 菜单 | `.txt` `.md` `.pdf` |
| meeting | 会议材料 | `.txt` `.md` `.pdf` |

- 解析文本后存入 `session_store.context_material`
- LLM system prompt 注入材料摘要（最多约 3500 字）
- 情景卡片 / 对话框显示材料加载状态

扫描版 PDF / 图片 OCR 解析见 **PR-04d**；PPT/PPTX 解析留待 PR-04e。

## PR-04c-b：材料顶替随机子情景（本改动）

**未上传材料时**：行为与 PR-04b 一致——实时模式随机抽取子情景（咖啡厅、迭代会等）。

**上传材料后**：不再使用 `pick_variant()` 的随机结果，而是由 LLM（无 Key 时用关键词 mock）根据材料**推导专属子情景**，并贯穿整场对话：

| 场景 | 示例 |
|------|------|
| meeting + 信号调制 PDF | → 学术研讨会 / 论文讨论会（而非随机迭代复盘会） |
| interview + RF 天线简历 | → 消费电子 / 商业航天 / 车载雷达等公司之一（与简历领域匹配） |
| ordering + 上传菜单 | → 餐厅类型与菜系由菜单内容推断 |

推导结果写入 `session_store.scene_context`（`variant_id` 以 `upload_` 开头，`derived_from_upload: true`），并用于：

- 实时模式：情景卡片 + 定制开场白 + TTS
- 一问一答模式：定制开场白 + 情景系统消息 + 后续 LLM 多轮

## 实现思路

```text
选场景 → 可选上传文件 → POST /api/session/start (multipart)
        │
        ▼
  context_extractor.extract_context_material()
        │
        ├─ 有上传 ──► context_scene.derive_variant_from_context()  替换 pick_variant
        └─ 无上传 ──► pick_variant() [仅 realtime]
        │
        ▼
  scene_opening.generate_realtime_opening(derived_from_upload=True)
        │
        ▼
  session_store.scene_context + context_material
        │
        └─► llm.reply_in_scenario(..., scene_context, context_material)
```

关键文件：

- `backend/app/services/context_scene.py` — 材料 → 子情景
- `backend/app/prompts/context_scene_derivation.txt` — LLM 推导 prompt
- `backend/app/api/session.py` — 有材料时走推导分支（turn / realtime 均适用）

## API

`POST /api/session/start`（`multipart/form-data` 或 JSON 无文件）

| 字段 | 类型 | 说明 |
|------|------|------|
| `scenario_id` | form | 必填 |
| `mode` | form | `turn` / `realtime` |
| `context_file` | file | 可选；有则触发材料驱动子情景 |

响应：`context_loaded`, `context_type`, `context_filename`, `context_preview`,  
以及 `variant_id`（`upload_*`）、`variant_label`、`scene_description` 等。

## 测试方式

1. **无上传 + 实时**：仍为随机子情景（如意大利餐厅、迭代会）
2. **meeting + 信号调制 TXT**：`variant_id` 应为 `upload_academic_seminar`，情景含「学术」
3. **interview + RF 天线简历**：`variant_id` 为 `upload_consumer_electronics` 等之一
4. **一问一答 + 上传**：对话框显示定制情景说明 + 非 catalog 固定开场
5. `pytest tests/test_context_scene.py tests/test_session.py` 通过
