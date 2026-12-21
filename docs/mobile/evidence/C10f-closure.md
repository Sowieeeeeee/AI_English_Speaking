# C10f · C10 双模式练习闭环收口

2026-12-18，北京时间。范围为 G2-01 手机开发和 G5-01 同名分支同步。真实请求只使用项目 `.env` 中已有的供应商凭证和本机生成的合成英语，没有发送简历、个人资料或真人录音。

## 已交付

- Android 原生新增 `EventChannel` PCM 帧流。`AudioRecord` 按 16 kHz、单声道、PCM16 采集，Dart 端按 900 ms 静音和至少 250 ms 有声窗口提交连续话轮。
- 连续模式收到用户声音时清理旧回复并新建话轮，按住说话模式保持原有手动提交路径。取消、后台和页面关闭会停止流、释放连接并清理未完成回复。
- 手机创建和恢复实时会话都请求 `audio_format=pcm16`。后端开场与恢复开场使用 DashScope PCM16，实时回复也使用 PCM16，Web 端默认 MP3 不变。
- 服务端断开后本地会话仍可恢复。恢复后继续使用同一服务端会话和本地 SQLite 会话记录，结束后可正常收尾和删除。

## 真实后端联调

健康检查确认 `mock_mode=false`、Qwen ASR、Qwen LLM 和 CosyVoice TTS 均已配置。

- 合成英语实时会话创建成功，开场返回 `audio/pcm`，音频长度 128000 bytes。
- 实时话轮返回真实 `transcription_final`、真实 `reply_text` 和 `reply_audio`。一轮回复收到 166400 bytes PCM16 音频。
- 两轮恢复测试在关闭第一条 WebSocket 后重新连接同一会话。两轮都返回真实转写、文本回复和 PCM16 音频。服务端 transcript 保留开场、两条用户消息和两条助手消息，随后 `/api/session/end` 和删除均返回成功。
- 真实联调使用的响应正文只在内存中处理，报告不保存原始音频、Key、会话 ID 或完整模型响应。

## 自动检查

```text
.venv\Scripts\python.exe -m pytest -q
299 passed, 1 existing Starlette/httpx deprecation warning, 2 subtests passed

flutter analyze --no-pub
No issues found

flutter test
46 tests passed

.venv\Scripts\python.exe -m pip check
No broken requirements found

flutter build apk --debug
√ Built build\app\outputs\flutter-apk\app-debug.apk
SHA-256: DEF8E0EB55A23FBFC6AD1A38A755D333D846477CD075B3ACF6EA46649BDC96CE
```

本次 APK 构建没有注入 `COACH_BACKEND_URL`，用途是验证原生音频流和编译链。联网真机包需要使用实际后端地址重新构建，例如 `flutter build apk --debug --dart-define=COACH_BACKEND_URL=https://<后端域名>`。为便于同一局域网内的临时联调，debug 变体允许 `http://<开发机局域网地址>:8000`，正式构建和外发仍只使用 HTTPS/WSS。正式 Android manifest 已声明 INTERNET 权限，避免 release 变体因只在 debug manifest 声明权限而无法联网。

## 剩余边界

Android APK 只完成了开发机构建，没有安装到真机。真机麦克风权限、外放和耳机播放、蓝牙、来电、锁屏、网络切换、声学首声和自动判停仍待用户在 C14 验收。iOS 尚未在 macOS/Xcode 构建。当前不把这些未测项标为 C10 通过。
