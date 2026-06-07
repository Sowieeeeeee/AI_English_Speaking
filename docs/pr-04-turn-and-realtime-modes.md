# PR-04：双模式对话（一问一答 / 实时对话）

## 功能描述

选择场景后可切换两种练习模式：

| 模式 | 练习中 UI | 结束后 |
|------|-----------|--------|
| **一问一答 (turn)** | 显示转写与 AI 回复，可逐条回放录音 | 原有对话框保留 |
| **实时对话 (realtime)** | 一次开始、麦克风常开；VAD 检测说完一句后自动 ASR→LLM→TTS；不显示文字 | 点「停止对话」后显示完整文字稿 + 「播放全部对话」 |

## 实现思路

```text
选场景 → 选模式 → POST /api/session/start { scenario_id, mode }
                         │
          ┌──────────────┴──────────────┐
          ▼                             ▼
    mode=turn                      mode=realtime
    按住说话 + 气泡 UI              VAD 自动切段 + 连续聆听
          │                             │
          └──────────────┬──────────────┘
                         ▼
              POST /api/dialogue（共用 ASR→LLM→TTS）
                         ▼
              POST /api/session/end
                         ▼
         GET /api/session/{id}/transcript（实时模式回顾）
         客户端 turns[] 时间轴播放
```

- 会话 `SessionRecord.mode`：`turn` | `realtime`
- 实时模式音频存于前端 `state.turns`，服务端存文本 transcript
- PR-04 仍使用 HTTP 逐轮对话；VAD / WebSocket 流式留待后续

## 配置

无新增环境变量，沿用百炼 ASR / LLM / TTS 配置。

## 测试方式

1. `.\run.ps1` 启动，选场景与模式
2. **模式一**：按住说话，应显示转写与回复
3. **模式二**：开始练习后自动进入实时对话；说完一句并停顿约 1 秒，AI 自动语音回复
4. 点击「停止对话」后，应显示文字稿与「播放全部对话」
5. `pytest` 通过（含 `test_session_transcript_*`）
