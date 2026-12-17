# C10a · 供应商无关双模式练习控制层

2026-12-17 · 使用 `Sowieeeeeee` 提交身份 · G2-01 手机开发范围。

## 已交付

- 新增 `RealtimePracticeController`，把录音开始、录音结束、PCM 分块发送、手动提交、事件接收、回复音频取出、播放进度保存和取消连接成状态机。
- 明确区分空闲、录音、提交中、等待回复、播放中、失败和关闭状态。非法状态转换会立即返回错误。
- AI 完成事件后仍保留最近话轮的播放定位，允许实际播放完成后把毫秒数写入已经完成的数据库话轮。
- 增加 `PracticeDatabase.updateRealtimePlayback`，允许终态话轮追加唯一播放进度事件，重复事件仍被数据库拒绝。
- 控制层只接收供应商无关的 `RealtimeEvent`，没有加入千问、BosonAI、WebSocket 或 API Key 逻辑。

## 自动检查

新增 `test/practice_controller_test.dart`，使用假传输、假录音和真实临时 SQLite 文件覆盖正常话轮、回复音频进入播放态、终态播放进度保存、空录音失败和取消。`flutter analyze --no-pub` 无问题，Flutter 全套测试 38 项通过。

## iOS 构建边界

本次未重复构建 Android。Windows 上的 Flutter 不提供 iOS 构建子命令，当前环境没有 macOS/Xcode，无法生成 iOS.app 或 IPA。iOS 工程文件保留，需在 macOS/Xcode 环境单独构建和签名。真机安装与验收由项目负责人执行。

## 未覆盖与边界

- 控制层尚未接入 `PracticePage`，没有真实供应商传输、网络重连、自动判停或真实音频播放队列。
- 没有调用 API、发送语音或使用个人资料。没有进行 Android 或 iOS 真机验证。
