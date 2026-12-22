# C14 · Android 内测验收准备

2026-12-21。此记录只覆盖可在开发机完成的准备工作，不代替 Android 真机 R1 验收。

## 已完成

- 增加 `scripts/mobile-c14-android.ps1`，可核对 APK SHA-256、包名、版本、INTERNET/录音权限、ADB 设备数量和后端健康状态。
- C11–C13 代码已接入，Flutter 全量测试和静态分析通过。
- 当前 Android debug 产物：`mobile/build/app/outputs/flutter-apk/app-debug.apk`
- 当前 SHA-256：`C8F994E6CDFA0EE1DF1C67ABF3D75E1A218B6BFA462ABFD0B23EFB2F4BF88C96`
- 包名：`com.speakingcoach.practice.dev`，版本：`0.1.0`，已核对 INTERNET 和 RECORD_AUDIO 权限。
- 正式 C14 重新构建必须使用 HTTPS 后端。推荐命令已冻结为：

```powershell
.\scripts\mobile-c14-build-https.ps1 `
  -BackendUrl https://<后端域名> `
  -Install
```

脚本会先注入 `COACH_BACKEND_URL` 构建 APK，再用 `-RequireHttps` 检查包和后端健康状态。已有 `mobile-c14-android.ps1` 也支持 `-RequireHttps`，可检查已经构建的包。

## 真机执行命令

```powershell
.\scripts\mobile-c14-android.ps1 `
  -ApkPath .\mobile\build\app\outputs\flutter-apk\app-debug.apk `
  -BackendUrl https://<后端域名> `
  -RequireHttps `
  -Install
```

安装后按 [ACCEPTANCE.md](../ACCEPTANCE.md#r1) 执行 M0–M6、耳机/蓝牙、网络切换、锁屏、来电、删除和升级用例。脚本不会自动读取或输出 API Key。

## 当前阻塞

本次开发环境没有检测到 Android 真机，尚未安装、录音、播放或测量声学延迟。当前 APK 还不是正式 HTTPS 地址构建结果。C14 仍为“待真机验收”，不能把 debug 构建或局域网健康检查标为 R1 通过。
