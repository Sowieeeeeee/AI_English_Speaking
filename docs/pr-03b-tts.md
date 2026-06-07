# PR-03b：百炼 CosyVoice TTS 朗读

## 目标

AI 助手回复后自动朗读，与 ASR / LLM 统一走阿里云百炼（DashScope）。

## 实现

- `backend/app/services/tts.py`：`cosyvoice-v3-flash` + 音色 `longanyang`，`language_hints=["en"]`
- `POST /api/dialogue` 响应新增：`assistant_audio_base64`、`assistant_audio_mime`、`mock_tts`
- 前端 `frontend/js/tts.js`：收到回复后自动播放 MP3；无云端音频时用浏览器 `speechSynthesis` 兜底
- 朗读与录音/回放互斥：朗读中禁用「按住说话」

## 配置（`.env`）

```env
TTS_ENABLED=true
TTS_API_KEY=          # 可空，自动复用 LLM_API_KEY 或 ASR_API_KEY
TTS_MODEL=cosyvoice-v3-flash
TTS_VOICE=longanyang
```

## 验收

1. `MOCK_MODE=false` 且百炼 Key 已配置时，健康检查显示 `TTS:CosyVoice`
2. 对话一轮后助手气泡带 🔊，并听到英文朗读
3. 朗读过程中无法开始新录音
4. `pytest` 全部通过（测试不调用真实 TTS API）
