# C10e · 移动实时回复固定 PCM16

2026-12-17，北京时间。范围为 G2-01 已批准的手机核心开发和 G5-01 同名分支同步。改动只涉及实时回复音频格式协商，不改变 Web 端默认播放格式。

## 已完成

- FastAPI 实时 WebSocket 接受 `audio_format=mp3` 和 `audio_format=pcm16`。省略参数时默认使用 MP3。未知值在连接开始阶段返回 `invalid_audio_format` 并关闭连接。
- TTS 在收到 `pcm16` 请求时使用 DashScope `PCM_16000HZ_MONO_16BIT`，事件标记为 `audio/pcm`。默认路径继续使用 SDK 默认 MP3 格式和 `audio/mpeg`。
- 手机 `BackendGatewayClient` 固定为实时连接追加 `audio_format=pcm16`。`ready` 事件带回实际协商格式，便于客户端诊断。
- 本地 `AudioTrack` 已按 16 kHz、单声道、PCM16 播放。此次没有修改 Android 原生音频实现。

## 检查

在 Windows 开发机执行了以下检查。

```text
.venv\Scripts\python.exe -m pytest -q tests/test_tts.py tests/test_realtime.py tests/test_dialogue.py
15 passed, 1 existing Starlette/httpx deprecation warning

flutter analyze --no-pub
No issues found

flutter test
44 tests passed

git diff --check
passed
```

测试覆盖默认 MP3、手机 PCM16 查询参数、格式回显、TTS 格式选择和未知格式拒绝。没有读取或写入密钥，没有发起真实供应商请求，没有构建 APK 或 iOS，也没有做真机声学验证。

## 后续边界

真实供应商输出的字节格式、播放首声延迟和不同设备的声学结果仍需在单独获准的真机任务中验证。Web 端继续使用原来的 MP3 数据路径。
