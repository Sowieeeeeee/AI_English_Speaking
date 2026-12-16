# C07a · Android 本地录音和临时回听

2026-12-16 · 基于 `1579cab` · 供应商无关的手机工程工作，属于 G2-01 已批准范围。

## 已交付

- Android 通过原生 `AudioRecord` 采集 16 kHz、单声道、PCM16 音频。
- 练习页提供按住说话、松手结束、取消和本机回听。
- 首次录音时由 Android 请求麦克风权限。拒绝权限时页面保留文字练习。
- 单次录音最多 60 秒，内存上限为 1,920,000 字节。录音数据只在当前题目内存中保留，不写 SQLite、不写文件、不上传。
- 朗读、录音和回听互斥。切题、退出页面、应用进入后台或销毁时停止并清理原生采集和播放。
- Android 原生播放使用 `AudioTrack`，回听结束和停止都会通知 Dart 层更新按钮状态。
- 回听在写入 PCM 后等待 `playbackHeadPosition` 到达完整帧数，避免把写入缓冲区误当成用户已经听完。等待有时限，超时会报告为未完成。
- Dart 端用操作代次丢弃权限、停止和回听的迟到回调，避免旧回调恢复错误状态。
- 长按结束发生在权限或录音启动回调之前时，手势代次会取消这次启动，避免松手后仍在后台录音。

## 自动检查

在 `mobile/` 执行了以下检查。

```text
dart format lib test
flutter analyze --no-pub       # No issues found
flutter test --no-pub          # 19 tests passed
```

新增 `test/voice_test.dart` 覆盖权限拒绝、权限回调迟到、取消录音、停止回听的迟到结果，以及 `stopAll` 的状态清理。既有练习和 SQLite 测试也全部通过。

Android 调试 APK 使用本机离线 Gradle 缓存构建，`apksigner` 的 v2 签名检查通过。构建产物为 `mobile/build/app/outputs/flutter-apk/app-debug.apk`，SHA256 为 `E02F3081F81A985701E4E01C722DD7E159279517170421F678EA438EC45A6C28`。该包是调试签名包，未安装真机。

## 未覆盖与边界

- 尚未在真实 Android 手机上验证麦克风、扬声器、蓝牙、来电、音频焦点和声学回声。模拟器没有替代真机结论。
- 尚未接入语音识别、模型对话或上传协议。录音完成后当前版本只支持本机回听，提交按钮仍不会产生转写。
- iOS 原生音频桥接尚未实现，也未在 macOS/Xcode 编译。
- Android 正式签名、安装覆盖、个人资料和真实 API 调用仍需单独授权。

因此 C07 仍为进行中，C08 和真实语音闭环保持未开始。
