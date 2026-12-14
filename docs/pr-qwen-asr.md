# PR: 通义千问 Qwen3-ASR-Flash 语音识别

## 功能描述

在 `MOCK_MODE=false` 且配置百炼 API Key 时，用户录音经 `qwen3-asr-flash` 转写为英文文本，气泡标注「通义千问 ASR」。

## 实现思路

- `ASR_PROVIDER=qwen` 时调用百炼 OpenAI 兼容接口。`auto` 可识别工作空间专属域名和 DashScope 通用域名。
- `ASR_API_KEY` 填完整密钥，`ASR_BASE_URL` 填同一业务空间 API Key 页左侧的兼容地址。详见[官方 ASR 接口文档](https://help.aliyun.com/zh/model-studio/qwen-asr-api-reference)。
- `POST {ASR_BASE_URL}/chat/completions`，`input_audio` 传 Base64 Data URL
- `asr_options.language=en` 面向英语口语练习
- 保留 `whisper` 与 `mock` 分支

## 测试方式

1. 配置 `.env` 后重启，录音应显示（通义千问 ASR）
2. 运行 `python -m pytest -q tests/test_asr.py tests/test_realtime_pilot.py`，通过模拟网络验证 URL、请求格式、配置拒绝和响应解析。真实识别结果另见[单项验证记录](mobile/evidence/C04f-asr.md)。
