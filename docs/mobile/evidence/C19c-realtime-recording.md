# C19c · Android 联网录音启动修复

2026-12-23。修复用户在联网会话开场音频播放期间按住说话时显示“无法开始录音”的问题。

## 根因

联网会话收到开场或上一轮 AI 音频后，Android `DeviceVoiceInput` 处于 `playing=true`。原来的 `startRecording()` 会在播放状态直接返回 `false`，实时控制器随后显示“无法开始录音”。这个判断发生在本地音频桥接层，与用户输入的 API Key 无关。

## 修复

实时控制器开始新话轮前，如果本机仍在播放 AI 音频，先调用 `stopPlayback()`，再创建服务端话轮并启动麦克风。新增回归测试，覆盖“开场回复播放中开始录音”的状态边界。

## 验证

- 定向控制器测试通过，新增 `stops an opening reply before starting the microphone`。
- Flutter 全量测试 61 项通过。
- `flutter analyze --no-pub` 通过。
- Android debug APK 离线构建成功，SHA-256 为 `872DA48CBDF3065D6D5FC4C4AF6CFB638B4AF12D706FD8E9AE1678D44FC0CF14`。
- APK 在 `2211133C` Android 16 真机安装成功。
- 收到联网开场音频后立即按住说话，录音成功启动，收到 ASR `Thank you.` 和 AI 回复，未再出现“无法开始录音”。

## 边界

本修复没有把 API Key 放入移动端请求，也没有改变后端供应商鉴权。当前真机包仍是局域网 HTTP debug 包，正式 HTTPS/WSS 和其他音频路由仍需单独验收。

