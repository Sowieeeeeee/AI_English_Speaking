# C16 · 发布候选复核

2026-12-21。此记录完成发布候选材料和审计工具，当前结论为“暂缓”。

## 候选范围

- Flutter/Dart：3.41.9 / 3.11.5
- Android：debug 内测包，包名 `com.speakingcoach.practice.dev`
- iOS：同一 Dart 业务逻辑，Swift 原生桥已接入，待 macOS/Xcode 构建
- 后端：FastAPI，移动端通过 `COACH_BACKEND_URL` 访问，正式构建要求 HTTPS/WSS

## 隐私和权限

- API Key 不编译进 APK，不写入 Dart、SQLite 或日志。供应商 Key 只由后端 `.env` 读取。
- 手机原始录音只保留在当前话轮内存，不写本机数据库。实时话轮只保存转写、助手文字和已确认播放毫秒数。
- 资料流程先预览再由用户编辑确认，联网会话只发送确认选段。原始文件不会写入本机练习数据库。
- Android 只声明 INTERNET 和 RECORD_AUDIO。iOS 增加麦克风用途说明，Keychain 用于加密凭证保存。

## 安装、恢复和回退

1. 从候选源码和锁定依赖构建 Android debug 包，执行 `scripts/mobile-c14-android.ps1` 核对 SHA、包名和权限。
2. 安装前保留上一测试包和本机数据库副本。升级失败时停止写入，恢复上一 APK 和数据库副本。
3. 后端切换只修改 `COACH_BACKEND_URL`，不把供应商 Key 放入构建参数。
4. 删除练习会删除本地会话、话轮和由复盘创建的重练。后端会话删除接口单独执行。

## 自动审计

```powershell
.\scripts\mobile-c16-audit.ps1
```

审计会核对当前分支、远端 SHA、APK 摘要、敏感路径和两个平台的未完成边界。

## 当前结论

- Python 全量回归：302 passed，1 个既有 Starlette/httpx 弃用警告
- Flutter 全量测试：48 passed
- Flutter 静态分析：通过
- Android debug APK：已构建，SHA-256 `C8F994E6CDFA0EE1DF1C67ABF3D75E1A218B6BFA462ABFD0B23EFB2F4BF88C96`
- MOCK 本地端到端冒烟：资料预览、确认选段、会话结束、复盘重试和删除均返回成功，最终会话快照不含未选标记
- Android 真机：未连接，C14 未通过
- iOS Xcode/签名/iPhone：当前 Windows 环境不可用，C15 未通过
- 发布建议：暂缓外发和上架，等待 C14/C15 独立证据后复核
