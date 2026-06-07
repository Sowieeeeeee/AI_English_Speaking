# PR2: 录音上传与语音识别 (ASR)

## 功能描述

用户在对话练习区 **按住说话** 录音，松开后将音频上传至 `POST /api/dialogue`，服务端进行 ASR 并将用户英文转写显示在聊天气泡中。默认 `MOCK_MODE=true`，按场景返回示例英文句，无需 API Key。

## 实现思路

- 前端：`MediaRecorder` 录音 → `FormData` 上传 `session_id` + `audio`
- 后端：`asr.transcribe()` — MOCK 按 `scenario_id` 映射示例句；否则调用 OpenAI 兼容 Whisper API
- 会话：`session_store.append_message()` 记录用户转写

## 测试方式

见 README「PR2 测试方式」；自动化：`pytest tests/test_dialogue.py`
