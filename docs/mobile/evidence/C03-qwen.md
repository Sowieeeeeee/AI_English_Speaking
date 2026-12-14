# C03 · 千问实时语音接入核对

2026-12-14，G0-01，`codex/mobile-speaking-coach`，起点与回退位置 `55edf65`。[千问适配器](../../../experiments/realtime/qwen.py) · [协议回放](../../../tests/test_realtime_benchmark_protocol.py) · [三路小样审批单](../G1-PILOT.md)

**结论**　开发机上可继续评估 `qwen3.8-omni-flash-realtime`。官方明确提示长期 Key 应保留在服务端。用户自己输入的长期 Key 也会出现在手机进程内，当前没有查到这种用法的例外。暂不把它列为手机首版已获支持的认证方式。真实模型、数据外发、费用和设备操作均为零。

## 已从官方文档确认

- [WebSocket 接入说明](https://help.aliyun.com/zh/model-studio/omni-realtime-websocket-access)要求这个型号使用业务空间专属域名。候选地域有北京和新加坡，实验只生成北京地址 `wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime`。只允许传入一个合法的域名标签，不能传入自定义主机或完整 URL。
- 握手在 Authorization 请求头使用 Bearer 凭据。[临时 Key](https://help.aliyun.com/zh/model-studio/generate-temporary-api-key)由安全后端签发，继承源密钥的全部权限，默认 60 秒，可设 1–1800 秒。尚未验证该型号、业务空间、连接续期和个人账号权限。项目没有代管密钥或签发服务。
- 服务端先发 `session.created`，客户端再发 `session.update`，等 `session.updated` 才追加音频。[客户端事件](https://help.aliyun.com/zh/model-studio/client-events)将 `turn_detection` 放在 session 顶层。实验设置 `semantic_vad`，手动模式设为 null 并主动提交和创建响应。音频为单声道 16 位 PCM，输入 16 kHz、输出拟用 24 kHz，字段为 `type: pcm` 与 `sample_rate`。真实握手须再次校验协商值。
- 可选输入转写固定为 `qwen3-asr-flash-realtime`，默认关闭。依据[服务端事件](https://help.aliyun.com/zh/model-studio/server-events)解析 `response.audio.delta`，对空转写、转写失败、音频和回复完成分开处理。手动打断先清本地播放再发 `response.cancel`。公开文档未确认与 Higgs 等价的按播放位置截断，保留“部分播放”状态，不猜测服务端记忆。真实服务是否自动取消、取消后的上下文一致性和实际停播均待测。
- [错误码](https://help.aliyun.com/zh/model-studio/error-code)覆盖鉴权失败、限流和额度不足。模拟实验拒绝重试。[模型规格](https://help.aliyun.com/zh/model-studio/qwen3-8-omni-flash-realtime)列出 196608 输入 Token、最大 65536 输出 Token、音频历史最多 100 轮且累计 600 秒、60 RPM 和 200 万 TPM。音频历史长度不能当作连接时长。北京每百万 Token 价格为音频输入 6 元、输出 12 元，文本输入 1.5 元、输出 4.5 元。输出语音和对应文本分别计费。
- [百炼常见问题](https://help.aliyun.com/zh/model-studio/faq-about-alibaba-cloud-model-studio)说明平台会存储调用产生的数据，并说明不会用于训练。具体音频及转写保留周期尚未确认。不能承诺数据只留在用户手机上。

## D1 结果

复现命令见[实验说明](../../../experiments/realtime/README.md)。Windows，Python 3.12.10，Node.js 24.21.0。实时相关 71 项、全套 Python 160 项、前端 Node 4 项全部通过。`pip check` 通过，保留原有的一条 Starlette 测试客户端弃用警告。

两个协议共用同一批内存回放，覆盖握手、拒绝、空转写、分片、首包、重复、乱序、取消、旧连接、断开与计费错误。另测了千问专属字段、临时凭证错误、转写失败和部分播放。尚无真实网络、账单、物理播放或模型质量结论。后续 C04 需 G1 批准。
