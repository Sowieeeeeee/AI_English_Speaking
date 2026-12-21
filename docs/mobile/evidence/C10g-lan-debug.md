# C10g · Android 局域网联调包

2026-12-21，北京时间。此项补齐 C10 真机联调所需的 debug 网络入口，未把真机声学结果提前记为通过。

## 变更

- 正式 Android manifest 声明 `android.permission.INTERNET`，避免 release 变体因只在 debug manifest 声明权限而无法联网。
- debug manifest 临时允许明文 HTTP，并覆盖主 manifest 的 `usesCleartextTraffic=false`。该开关只存在于 debug 变体，正式构建仍要求 HTTPS/WSS。
- `mobile/README.md` 和 C10f 收口记录补充局域网联调边界。

## 后端检查

使用根目录 `.env` 启动真实 FastAPI：

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

`/api/health` 从 `127.0.0.1:8000` 和本机局域网地址 `10.144.52.160:8000` 均返回 `status=ok`、`mock_mode=false`、ASR/LLM/TTS 已配置。随后用合成英语完成一条真实链路，事件顺序为 `ready → turn_started → transcription_final → reply_text → reply_audio → turn_complete`。开场音频为 273,920 bytes，输入 PCM16 为 94,720 bytes，回复 PCM16 为 267,520 bytes。测试会话已结束并删除。

## 构建产物

```powershell
flutter build apk --debug --no-pub --dart-define=COACH_BACKEND_URL=http://10.144.52.160:8000
```

Flutter 入口在本机首次执行时卡在 Gradle 插件元数据的网络等待，没有产生源码错误。随后使用同一组 Flutter 参数和已缓存依赖，以 Gradle `--offline` 方式完成等价的 `assembleDebug` 构建，下面的 SHA-256 对应该成功产物。

- 文件：`mobile/build/app/outputs/flutter-apk/app-debug.apk`
- 包名：`com.speakingcoach.practice.dev`
- SHA-256：`2FBEACEB1349EB2F91E7517405E9BB6FA0AACC94B6231096D36552122065EB3F`
- APK 已核对 `INTERNET`、`RECORD_AUDIO` 权限和 debug `usesCleartextTraffic=true`。

## 未覆盖

当前机器没有检测到 Android 设备，因此未安装或操作真机。手机必须与开发机处于可互通的同一网络，并在应用运行期间保持 FastAPI 进程。麦克风、外放、耳机、蓝牙、自动判停、插话、网络切换、锁屏和来电仍由项目负责人在真机执行并按 C14 单独留证。正式外发包需要实际 HTTPS 域名重新构建，不能使用此局域网 HTTP 地址。
