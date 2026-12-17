# C10c · 联网回复播放与会话收尾

2026-12-17 · 使用 `Sowieeeeeee` 提交身份 · G2-01 手机开发范围。

## 已交付

- `RealtimePracticeController` 在收到后端 `reply_audio` 后拼接 PCM16 音频，并调用平台 `VoiceInput` 播放。
- 播放结束由 `VoiceInput` 状态回调驱动，按 16 kHz 单声道 PCM16 长度计算并保存已播放毫秒数。
- 音频播放期间不显示保存本轮按钮，避免音频未播完就把话轮记为完成。
- 结束联网练习时调用 FastAPI `/api/session/end`。远端收尾失败时保留本地练习记录。
- 取消、后台切换和页面退出会停止本机录音与播放，并清空当前回复音频。

## 自动检查

`flutter analyze --no-pub` 无问题，Flutter 全套测试 42 项通过。控制器测试覆盖后端音频进入本机播放、播放状态和播放进度落库。没有重新构建 Android 或 iOS。

## 未覆盖与边界

- 未在真机验证 AudioTrack 实际出声、TTS 编码、蓝牙、外放、来电、锁屏和声学播放时长。
- 未调用 `.env` 中的真实供应商 API，未验证真实 WSS、证书、余额或云端重连。
