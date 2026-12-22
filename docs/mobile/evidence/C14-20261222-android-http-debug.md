# C14 · 2026-12-22 Android HTTP debug 真机记录

本轮按负责人要求暂不使用 HTTPS，使用同一局域网 HTTP debug 地址验证 Android 包和应用入口。该记录不代表正式外发或发布候选通过。

## 构建和安装

- 后端地址：`http://10.144.52.160:8000`
- 后端健康检查：`status=ok`，`mock_mode=false`
- 手机到开发机的 ICMP：成功，平均约 31 ms
- 构建方式：Gradle `--offline`，注入 `COACH_BACKEND_URL=http://10.144.52.160:8000`
- 包名：`com.speakingcoach.practice.dev`
- 版本：`0.1.0`
- 修复后 APK SHA-256：`221E8E7DABCB094C293D03EA702F3E88F51B28ED55377CA2F853A51287CCCEC2`
- ADB 安装：曾返回 `Success`

## 已观察结果

- 应用成功启动并显示练习首页。
- Android `INTERNET` 和 `RECORD_AUDIO` 权限均已授予。
- 进入联网对话入口时发现模型下拉框在长选项下出现 Flutter `OVERFLOWED BY 157 PIXELS`。
- 已修复为展开下拉框并对长选项单行省略。修复后 `flutter analyze --no-pub` 通过，Flutter 50 项测试通过，重新构建并安装修复包。
- 修复包截图中未再出现该溢出提示。设备随后再次断开，尚未完成真实录音和播放验证。

## 未完成的 R1 项目

设备连接不稳定，以下项目尚未记为通过：内置麦克风、外放、有线/USB 耳机、蓝牙耳机、自动判停、插话停播、网络切换、锁屏恢复、来电中断、删除/升级、无效 Key 和真实多轮手机练习。
