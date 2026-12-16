# C06a · Android BYOK 凭证安全存储

2026-12-16 · 基于 `b3002d6` · 供应商无关的本地凭证工作，属于 G2-01 已批准范围。

## 已交付

- 设置页可选择千问或 BosonAI，输入框默认隐藏内容。
- 用户不勾选记住时，密钥只保存在当前应用进程的 `CredentialStore` 内存中，应用退出后丢失。
- 用户主动勾选记住时，Android 原生层用 Android Keystore 生成不可导出的 AES 密钥，以 AES-GCM 加密后把密文保存到应用私有 SharedPreferences。普通偏好中没有明文 API Key。
- 保存、状态检查、替换和删除都按供应商分开处理。页面不会从安全存储读回明文 Key。删除会清理本机密文、Keystore 条目和当前会话引用。
- 没有实现任意地址、URL 参数、日志输出或网络发送。当前密钥只为后续 C08 适配器保留，不能单独触发真实请求。
- Android 不可用安全存储时显示错误，不降级为明文保存。页面只显示是否有密文，不会解密并回显 API Key。桌面、iOS 和其他平台不创建这条 Android 通道。

## 自动检查

在 `mobile/` 执行：

```text
dart format lib test
flutter analyze --no-pub       # No issues found
flutter test --no-pub          # 22 tests passed
```

新增 `test/credential_test.dart` 覆盖临时密钥与已保存密钥分离、供应商隔离、状态检查、保存/删除调用，以及空值和超长值在到达平台通道前被拒绝。Android 调试 APK 使用离线 Gradle 缓存构建，`apksigner` v2 检查通过，SHA256 为 `BFB649F8C6DBF80C7616DBF7205AD74E0B332CCAA6FCEFEFE4F3BE336C763EB5`。

## 未覆盖与边界

- 尚未把凭证接入千问、BosonAI 或任何真实网络请求，未验证供应商权限、地域、费用和 HTTPS/WSS 协议。C08 需要由原生连接层在受控范围内使用已保存凭证。
- 尚未在真机验证锁屏、生物识别、设备迁移、系统备份恢复和 Keystore 锁定后的提示。应用 manifest 禁止备份，正式安全审查仍待 C06 完成。
- iOS Keychain、证书绑定、重定向限制、请求日志过滤和密钥轮换仍未实现。
- 正式签名、个人密钥、真实资料和外发实验仍需单独人工确认。

因此 C06 仍为进行中，C08 保持未开始。

## C06b 补充 · 固定 WSS 目标策略

`mobile/lib/security/endpoint_policy.dart` 只构造两类已登记地址。千问要求合法的业务空间标签并固定北京域名、路径和模型参数。BosonAI 使用固定官方主机、路径和模型参数。校验会拒绝用户信息、端口、片段、替代主机和替代模型参数。新增测试覆盖正常构造、恶意地址和格式错误的业务空间。该策略尚未连接网络层，不能代替证书校验或供应商鉴权。
