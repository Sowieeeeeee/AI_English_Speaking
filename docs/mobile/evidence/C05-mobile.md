# C05 · 手机练习原型

2026-12-15 · 基线 `7c45f22` · [G2-01 / G5-01](../TRACKER.md#approvals) · [移动工程](../../../mobile/README.md)

模型测试独立进行，手机工程先实现与供应商无关的流程。四个场景各有三道固定英文问题、作答提示和参考表达。自定义场景可填角色与英文首问，后续两题使用固定追问。看题与听题是练习展示方式，正式的按住说话和连续通话仍属 C07、C08、C10。模拟回答只在调试模式出现。仅口述时写明无转写，不虚构用户原话。此存档先用内存保存进度。

Flutter 3.41.9，Dart 3.11.5，Gradle 8.14，Android Gradle 插件 8.11.1，编译平台 36，最低 API 24。依赖见 [pubspec.lock](../../../mobile/pubspec.lock)。调试安装包 ID 为 `com.speakingcoach.practice.dev`，不复用正式签名。

- `flutter pub get --offline`、`flutter analyze --no-pub` 和 `flutter test --no-pub` 通过。10 项组件测试覆盖 8 种组合、小屏续练、结束和删除确认、语音包缺失与后台停止。朗读器在测试中使用替身。
- 标准 Flutter 构建尝试在远程依赖解析期间停止。改用同一工程的 Gradle `:app:assembleDebug` 离线构建。针对本机构建缓存的仓库来源不匹配，临时将已核对摘要的依赖复制到构建目录作为本地 Maven 仓库，用本机 SDK 37.0.0 的 AAPT2，并把未缓存的 Kotlin 协程 1.7.1 调整为缓存中的 1.7.3。仅对本次构建生效。未修改全局 Gradle 或关闭证书校验。
- 调试 APK 构建成功，`apksigner verify` 通过。包含 arm64-v8a、armeabi-v7a 和 x86_64。Flutter 调试清单声明网络权限，无录音权限。未接入模型、未读取测试密钥或启动付费连接。
- 未安装真机，未实测系统朗读和扬声器。当前 Windows 无 Android 模拟器硬件加速，也未编译 iOS。测试记录不能代替实机验收。
