# C15 · iOS 适配准备

2026-12-21。此记录覆盖源代码适配和静态准备，不代替 macOS/Xcode 编译或 iPhone R1 验收。

## 已实现

- Flutter 在 iOS 启用与 Android 相同的 `DeviceVoiceInput` 和 `DeviceCredentialStore` 入口。
- `Info.plist` 增加麦克风用途说明。
- `AppDelegate.swift` 增加 AVAudioSession、AVAudioEngine、16 kHz 单声道 PCM16 录音帧、WAV 包装播放、播放完成事件和 Keychain 凭证存储。
- 文件选择使用 iOS 13 兼容的 `UIDocumentPickerViewController(documentTypes:in:)`，与工程部署目标一致。
- 录音、播放、切后台和安全存储均使用与 Dart 端现有 channel 名称兼容的协议。
- `scripts/mobile-c15-ios.ps1` 可在 Windows 上做源文件就绪检查，在 macOS 上可继续接入 `xcodebuild`。

## 当前阻塞

当前开发机是 Windows，没有 Xcode、iOS SDK 或 iPhone。未执行 `flutter build ios`、签名、安装和真机声学验收。C15 不能标记为通过，需在 macOS/Xcode 执行：

```bash
cd mobile
flutter pub get
flutter build ios --no-codesign
```

随后再按 R1 记录开发签名、设备类别、产物摘要、音频路由和系统中断结果。
