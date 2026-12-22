# 英语口语陪练 · 手机端

[开发任务](../docs/mobile/TRACKER.md) · [手机验收](../docs/mobile/ACCEPTANCE.md#m0)

Flutter 3.41.9、Dart 3.11.5，Android 调试包 `com.speakingcoach.practice.dev`。在本目录执行以下命令。

```powershell
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
```

选择面试、点餐、会议或自定义场景。联网练习可先预览 TXT、Markdown 或 PDF，再编辑确认发送的选段。看题时可点喇叭朗读英文。听题时默认隐藏文字，如本机缺英语语音包，会显示题目。回答区支持按住说话、松手结束和本机临时回听，也可以在进入下一题前记下文字。录音最多 60 秒，只留在内存中，不写数据库、不上传。联网练习结束后可查看逐条复盘，在确认建议后生成短重练。调试版可点“用示例模拟回答”，回看时会单独标记。

应用入口在 [main.dart](lib/main.dart)。[练习内容](lib/practice/lesson.dart)、[本机朗读](lib/practice/reader.dart)与[练习页](lib/ui/practice_page.dart)分开。[本机数据库](lib/data/practice_database.dart)保存题目与已提交的答案。直接返回可保留进度，重新进入时从下一道未完成的题目继续。记录页支持单条删除，设置页可清空。未提交的草稿不会保存。

手机端不会读取仓库根目录 `.env`，也不会把供应商 API Key 编译进应用。联网模式通过 `--dart-define=COACH_BACKEND_URL=https://后端域名` 连接 FastAPI，后端从 `.env` 读取 ASR、LLM、TTS 和其他供应商配置。设置页的 API Key 输入保留给后续 BYOK 方案，当前联网模式不使用它。录音需要用户允许麦克风权限，系统语音服务需要本地英语语音包。数据库没有额外文件加密，请勿把密钥或私密资料填入练习题。iOS 工程待 macOS 编译验证。

联网模式的 FastAPI 入口为 `/api/session/start`、`/api/realtime/options` 和 `/api/realtime/{session_id}`。手机会在创建和恢复会话时请求 PCM16 开场，并在 WebSocket 查询参数中请求 `audio_format=pcm16`。后端返回 16 kHz、单声道、16-bit 原始 PCM，供原生 `AudioTrack` 播放。Web 端省略该参数时仍使用 MP3。开发地址示例为 `--dart-define=COACH_BACKEND_URL=http://10.0.2.2:8000`，真机正式测试应使用设备可访问的 HTTPS 域名。联网设置页会读取网关可用的实时模型，选择只写入当前会话请求，不发送 API Key。兼容管线和 Qwen Audio Realtime 都复用同一套手机事件协议。

正式 C14 包使用 `scripts/mobile-c14-build-https.ps1 -BackendUrl https://<后端域名>` 重新构建。仅 debug 变体临时允许明文 HTTP，便于手机与同一局域网内的开发机联调，不能用于正式验收或外发包。真实后端联调已完成，Qwen Realtime 真请求、Android 真机声学和网络验收仍待 C14。
