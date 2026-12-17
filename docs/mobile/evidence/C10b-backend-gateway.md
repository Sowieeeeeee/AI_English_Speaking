# C10b · FastAPI 后端网关与手机联网模式

2026-12-17 · 使用 `Sowieeeeeee` 提交身份 · G2-01 手机开发范围。

## 已交付

- 手机端新增 `BackendGatewayClient`，通过 `COACH_BACKEND_URL` 构建参数连接现有 FastAPI `/api/session/start` 和 `/api/realtime/{session_id}`。
- HTTPS 自动映射到 WSS，后端地址拒绝用户信息、查询参数、片段和非 HTTP(S) 协议。
- WebSocket 二进制消息发送 PCM16，JSON 事件映射为准备、转写、AI 文本、音频、完成、取消和错误事件。
- 首页在配置后端地址且平台支持录音时显示“联网对话”。启动联网练习先创建服务端会话，再用服务端会话 ID 绑定本地 SQLite 练习。
- FastAPI 继续从仓库根目录 `.env` 读取 `ASR_API_KEY`、`ASR_BASE_URL`、`ASR_MODEL`、`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`、`TTS_*` 以及实验配置。手机端不读取 `.env`，API Key 不进入 APK、Dart、SQLite 或移动端请求头。

## 构建和测试

使用后端地址构建移动端调试包时传入 `--dart-define=COACH_BACKEND_URL=https://后端域名`。本次只运行 `flutter analyze --no-pub` 和 `flutter test --no-pub --reporter expanded`，完整测试 42 项通过，没有重新构建 Android 或 iOS。

新增 `test/backend_gateway_test.dart` 覆盖地址校验、HTTPS 到 WSS 映射、会话创建、HTTP 失败和请求中不出现 API Key。

## 未覆盖与边界

- 未调用 `.env` 中的真实供应商 API，未发送真实语音，未验证 FastAPI 部署地址、证书、WSS、余额或供应商返回格式。
- 未在真机运行联网模式。Android 和 iOS 构建仍按需执行，真机安装和验收由项目负责人完成。
