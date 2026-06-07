# PR-06：多轮对话记录与质量评分

## 产品目标

1. **对话持久化** — 每次练习结束后自动将完整对话记录保存到磁盘，服务器重启不丢失
2. **逐轮质量评分** — 调用 LLM 对每轮用户口语进行 5 维评分（语法 / 流利度 / 相关性 / 词汇量 / 综合），附带改进建议

**范围：** 所有场景（interview / ordering / meeting / custom）、两种模式（turn / realtime）。

---

## 方案概览

```text
用户结束会话 (End practice)
    ↓
POST /api/session/end
    ├─ 1. 标记 ended_at
    ├─ 2. 调用评分 LLM 对每轮 user turn 打分
    └─ 3. 将 transcript + scoring 保存为 sessions/{session_id}.json
    ↓
前端 summary 面板展示：
    ├─ 综合平均分 + 4 维度分数条
    ├─ 逐轮评分详情 + 改进建议
    └─ 历史会话列表（可点击加载回顾）
```

---

## 1. 对话持久化（P0）

### 1.1 存储

`backend/app/core/session_store.py` 新增磁盘读写能力：

| 方法 | 说明 |
|------|------|
| `save_to_disk(session_id, scoring)` | 保存为 `sessions/{id}.json` |
| `load_from_disk(session_id)` | 从磁盘加载会话 |
| `list_saved_sessions(limit=50)` | 列表（最新在前） |
| `get_or_load(session_id)` | 先从内存查，再从磁盘查 |

`end()` 方法不再直接触发持久化；由 API 层 `POST /session/end` 统一调用 `save_to_disk`。

### 1.2 JSON 格式

```json
{
  "session_id": "uuid",
  "scenario_id": "interview",
  "mode": "turn",
  "created_at": "2026-06-07T10:00:00+00:00",
  "ended_at": "2026-06-07T10:15:00+00:00",
  "scene_context": {...},
  "messages": [
    {"role": "assistant", "text": "...", "at": "...", "kind": "opening"},
    {"role": "user", "text": "...", "at": "..."}
  ],
  "scoring": {
    "scored_at": "...",
    "mock": false,
    "turns": [...]
  }
}
```

---

## 2. 对话评分（P0）

### 2.1 评分维度

| 维度 | 范围 | 说明 |
|------|------|------|
| Grammar | 1-10 | 语法准确性 |
| Fluency | 1-10 | 流利度与自然度 |
| Relevance | 1-10 | 与话题/场景的相关性 |
| Vocabulary | 1-10 | 词汇多样性与恰当性 |
| Overall | 1-10 | 综合评分 |
| Feedback | string | 简短英文改进建议（≤30 words） |

### 2.2 实现

**`backend/app/services/scoring.py`**（新建）：

- `score_session(transcript, scenario_id)` → 返回评分 dict
- 有 API Key 时调用 LLM（`qwen-plus`，temperature 0.3）
- 无 Key 或调用失败时 fallback 到 mock（随机 5-9 分 + 预设 feedback）
- JSON 解析容错：支持裸数组、markdown 代码块包裹、提取任意 `[...]`

**`backend/app/prompts/scoring.txt`**（新建）：
评分 system prompt，要求 LLM 返回 JSON 数组。

### 2.3 Mock 模式

```python
grammar: randint(6, 9)
fluency: randint(5, 9)
relevance: randint(6, 10)
vocabulary: randint(5, 9)
overall: round(avg of above)
feedback: 随机选择 8 条预设建议之一
```

---

## 3. API 变更（P0）

### 3.1 `POST /api/session/end`

结束会话 → 评分 → 持久化（容错：任一步失败不阻塞返回）：

```json
{"session_id": "...", "status": "ended", "scored": true}
```

### 3.2 `GET /api/session/{id}/summary`（替代原 501）

返回完整 transcript + scoring：

```json
{
  "session_id": "...",
  "scenario_name": "Job Interview",
  "turns": [...],
  "scoring": {
    "scored_at": "...",
    "mock": false,
    "turns": [{"turn_index": 1, "grammar": 8, ...}]
  }
}
```

### 3.3 `GET /api/sessions`（新增）

列出所有已保存会话（最新 50 条）：

```json
[{"session_id": "...", "scenario_id": "interview", "turn_count": 4, "has_scoring": true}]
```

### 3.4 `GET /api/sessions/{id}`（新增）

从磁盘加载历史会话（与 summary 相同响应格式）。

---

## 4. 前端变更（P0）

### 4.1 Summary 面板

- 综合平均分 + 星级显示
- 4 维度分数条（Grammar / Fluency / Relevance / Vocabulary）
- 逐轮评分 card（各维度数值 + feedback）
- Mock 评分标注 "MOCK scores" 徽章

### 4.2 历史会话

- "📋 Saved Sessions" 按钮
- 会话列表（场景、时间、轮数、评分状态）
- 点击加载完整回顾（含评分）

---

## 5. 关键文件

| 文件 | 变更 |
|------|------|
| `backend/app/core/session_store.py` | 改造：磁盘持久化 + 列表 + 加载 |
| `backend/app/services/scoring.py` | **新建**：LLM 评分服务 |
| `backend/app/prompts/scoring.txt` | **新建**：评分 prompt |
| `backend/app/api/session.py` | 改造：end 触发评分+保存；新增 list/get 端点 |
| `backend/app/api/summary.py` | 改造：实现 summary（替换 501） |
| `backend/app/models/schemas.py` | 新增：ScoreDetail, TurnScore, SessionSummaryResponse, SessionListItem |
| `frontend/index.html` | 改造：评分 DOM + history 面板 + 按钮 |
| `frontend/css/style.css` | 新增：评分卡片、分数条、历史列表样式 |
| `frontend/js/api.js` | 新增：getSummary, listSessions, getSavedSession |
| `frontend/js/app.js` | 新增：renderScoring, loadHistory；改造 endPractice |
| `tests/test_scoring.py` | **新建**：7 条测试 |
| `docs/pr-06-history-and-scoring.md` | **新建**：本文档 |

---

## 6. 验收标准

1. ✅ 完成一轮对话 → End practice → `sessions/{id}.json` 生成
2. ✅ JSON 中 `scoring.turns` 长度 = user turn 数，每项含 6 个字段
3. ✅ Mock 模式分数在 5-10 范围
4. ✅ `GET /api/sessions` 返回历史列表
5. ✅ `GET /api/session/{id}/summary` 返回 transcript + scoring
6. ✅ 前端展示平均分、维度条、逐轮 feedback
7. ✅ 服务器重启后历史会话可加载
8. ✅ `pytest` 全通过（76 + 7 = 83 条）

---

## 7. 风险与回退

| 风险 | 缓解 |
|------|------|
| LLM 评分 JSON 解析失败 | 多层容错解析 + fallback 到 mock |
| 评分增加 end 延迟 2-5s | 前端显示 "Analyzing…" 加载态 |
| sessions/ 文件过多 | 列表限 50 条；后续可加清理 |
| 磁盘写入权限 | try/except 不阻塞 end 返回 |

回退：仅 revert `scoring.py` 与 summary 中评分调用；持久化保留。

---

## PR 栈

```text
PR-05d  生动教学 + $ LaTeX 清洗
PR-05f  自定义短回复
PR-05e  体感速度
PR-05h  多页材料结构化
PR-05i  语音友好公式
PR-06   多轮对话记录与质量评分  ← 本文档
```
