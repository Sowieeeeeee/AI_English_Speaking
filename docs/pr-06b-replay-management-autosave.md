# PR-06b：对话回放、记录管理与自动保存/恢复

## 产品目标

在 PR-06（持久化+评分）基础上新增三项能力：

1. **逐条回放** — 任一 turn 可单独朗读，也支持整体顺序回放
2. **记录管理** — 按场景筛选、删除无用记录、一键复制文本
3. **自动保存 + 断点恢复** — 每轮对话自动存盘，刷新后恢复未完成会话

**范围：** 所有场景、两种模式。

---

## 1. 逐条回放 + 整体回放（P0）

### 实现

纯前端，使用浏览器 `speechSynthesis` API：
- 每个 transcript turn 后加 🔊 按钮，点击即朗读
- 朗读中按钮变为 ⏹，再次点击停止
- "Play full conversation" 改为逐条 TTS 顺序播放

**`frontend/js/app.js`**：
- `SpeechReplay` 模块：`speak(text, onEnd)` / `stop()` / `isSpeaking()`
- `renderTranscript()` 中每条 turn 追加 replay + copy 按钮

### 交互

```
Transcript:
  Assistant: Tell me about yourself.  [🔊] [📋]
  You: I am a software engineer.     [🔊] [📋]
```

---

## 2. 记录管理（P0）

### 2.1 按场景筛选

History 面板顶部 `<select>`：All / Interview / Ordering / Meeting / Custom → 前端过滤

### 2.2 删除记录

**后端**: `DELETE /api/sessions/{session_id}` → 删除 `sessions/{id}.json`

**前端**: 每条 history item 右侧 🗑 按钮 → confirm → 删除 → 刷新列表

### 2.3 复制文本

每个 turn 旁 📋 按钮 → `navigator.clipboard.writeText()` → Toast 提示 "Copied!"

---

## 3. 自动保存 + 断点恢复（P0）

### 3.1 自动保存

| 触发时机 | 实现 |
|----------|------|
| 每轮对话后 | `dialogue.py` 回复完成后调用 `session_store.auto_save()` |
| 30s 定时器 | 前端 `setInterval` → `POST /api/session/{id}/autosave` |

**新增 API**: `POST /api/session/{session_id}/autosave`
- 保存当前 messages，不评分、不 end

### 3.2 断点恢复

**流程**:
```
Start Practice → 检查该 scenario 的 active session
→ 有 → confirm 弹窗 "You have an unfinished session (N turns). Resume?"
  → Yes → POST /api/session/{id}/resume → 恢复对话 + 聊天记录
  → No  → 创建新 session
```

**检测**: `GET /api/sessions?active=true` → 返回 `ended_at` 为 null 的会话

**恢复**: `POST /api/session/{session_id}/resume`
- 加载磁盘 session 到内存
- 返回 SessionStartResponse（含 opening_reply）
- 前端恢复聊天气泡

---

## 4. 关键文件

| 文件 | 变更 |
|------|------|
| `backend/app/core/session_store.py` | `auto_save()`, `delete_from_disk()`, `get_active_session()`, `adopt_session()`, `list_saved_sessions(active_only=)` |
| `backend/app/api/dialogue.py` | 回复后触发 `auto_save()` |
| `backend/app/api/session.py` | 新增 `POST /{id}/autosave`; `POST /{id}/resume` |
| `backend/app/main.py` | 新增 `DELETE /api/sessions/{id}`; list 支持 `?active=true` |
| `backend/app/models/schemas.py` | `SessionStartResponse` 加 `resume_session_id` |
| `frontend/js/app.js` | SpeechReplay; 逐条回放; 筛选/删除/复制; auto-save 定时器; resume 检测 |
| `frontend/js/api.js` | `deleteSession()`, `autoSave()`, `resumeSession()` |
| `frontend/index.html` | 筛选下拉; 删除按钮; replay/copy 按钮 |
| `frontend/css/style.css` | 新按钮/工具栏/toast 样式 |
| `docs/pr-06b-replay-management-autosave.md` | **新建** |

---

## 5. 验收标准

1. ✅ 点击任一 turn 的 🔊 → 浏览器朗读该文本；再次点击停止
2. ✅ 筛选下拉 → history list 只显示该场景记录
3. ✅ 点击 🗑 → confirm → 记录从磁盘删除
4. ✅ 点击 📋 → 文本复制到剪贴板
5. ✅ 发一轮对话后 `sessions/{id}.json` 自动更新
6. ✅ 刷新页面 → Start 同场景 → 弹窗提示恢复 → 恢复对话历史
7. ✅ 83 tests pass

---

## PR 栈

```text
PR-06   多轮对话记录与质量评分
PR-06b  对话回放、记录管理与自动保存/恢复  ← 本文档
```
