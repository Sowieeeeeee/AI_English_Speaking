# PR: 通义千问 Qwen3-ASR-Flash 语音识别

## 功能描述

在 `MOCK_MODE=false` 且配置百炼 API Key 时，用户录音经 `qwen3-asr-flash` 转写为英文文本，气泡标注「通义千问 ASR」。

## 实现思路

- `ASR_PROVIDER=qwen` 时调用 DashScope OpenAI 兼容接口
- `POST {ASR_BASE_URL}/chat/completions`，`input_audio` 传 Base64 Data URL
- `asr_options.language=en` 面向英语口语练习
- 保留 `whisper` 与 `mock` 分支

## 测试方式

1. 配置 `.env` 后重启，录音应显示（通义千问 ASR）
2. `pytest` 在 MOCK 模式下仍通过
