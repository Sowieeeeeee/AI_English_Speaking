# C02 · Higgs Realtime 1.5 接入核对

2026-12-14，G0-01，`codex/mobile-speaking-coach`，起点与回退位置 `bcb63b1`。[实验实现](../../../experiments/realtime/higgs.py) · [共用状态处理](../../../experiments/realtime/protocol.py) · [离线回放](../../../tests/test_realtime_benchmark_protocol.py)

**结论**　可以继续评估公开的 `higgs-realtime-1.5` 协议。手机客户端直接持有个人长期 Key 的接入方式仍未确认。宣传中的 Duplex 演示不计入结果。未用账号、凭据、麦克风或外部模型，实际请求和费用均为 0。

## 已从官方文档确认

- [连接与会话](https://docs.boson.ai/models/higgs-realtime/guides/connections-and-sessions) 给出 `wss://api.boson.ai/v1/realtime?model=higgs-realtime-1.5`。由客户端先发 `session.update`，首个确认是 `session.created`。后续配置用 `session.updated`。本实验不在连接后改配置。
- 服务端用 Authorization 请求头携带 Bearer 凭据。手机和浏览器的公开方案由可信服务[签发短期凭证](https://docs.boson.ai/api-reference/realtime/client-secrets)，客户端通过 WebSocket 子协议提交。凭证生存时间默认 600 秒，范围 10–7200 秒。仓库没有签发服务。处理地域、音频与转写留存期限、个人自带长期 Key 的产品适用性及目标账号访问权待确认。
- 按[音频格式](https://docs.boson.ai/models/higgs-realtime/guides/audio-and-voices)和[客户端事件](https://docs.boson.ai/api-reference/realtime/client-events)配置 `audio/pcm`、单声道有符号 16 位小端、输入 16 kHz、输出 24 kHz。使用 `session.audio.input.turn_detection` 的语义模式，手动模式为 null。手动提交后另发 `response.create`。启用用户转写需要 `higgs-stt-3.1`，实验默认关闭。模型语音字幕与用户转写是不同的事件。
- [服务端事件](https://docs.boson.ai/api-reference/realtime/server-events)中首个有效 `response.output_audio.delta` 的本地接收时间记入 `rx_ms`。按连接代次、事件和回复 ID 去重。模拟仅处理一个音频内容块的连续分片，不接受同一回复内的多音轨或切换内容索引。用户转写只判断有无文字，未实现教学复盘。
- 依据[打断说明](https://docs.boson.ai/models/higgs-realtime/guides/turn-detection-and-interruptions)，检测到插话先清本地队列。服务端检测自动打断时不再发取消。手动打断未完成回复时发 `response.cancel`。有已接收但未播放的音频时发 `conversation.item.truncate`，使用已确认播放的采样数计算毫秒。服务端生成结束后仍可能有本地积压。
- [连接限制](https://docs.boson.ai/api-reference/realtime/overview)包括最长 60 分钟、空闲约 5 分钟。单条追加的 Base64 上限 1,048,576 字节，实验客户端主动限制到每次最多 1 秒输入。3000 表示凭证无效或过期，4429 表示额度问题，1013 表示并发受限。均终止本次实验，不自动重连或重试。
- [计价](https://docs.boson.ai/pricing)按每百万 Token 收费，非缓存输入 0.75 美元、缓存输入 0.25 美元、输出 4.50 美元。可选转写另收每分钟 0.0025 美元。音频按分钟展示的价格是估算。[账单上限](https://docs.boson.ai/account-billing/usage-and-limits)和账号余量需在外发前另核对。

## D1 结果

按照[实验命令](../../../experiments/realtime/README.md)在 Windows、Python 3.12.10 运行。初次收集测试时缺失一个参数，补齐后重跑。实时相关 44 项和全套 133 项通过，保留 C00 的一条测试客户端弃用警告。

模拟消息经 JSON 编解码。覆盖握手、语音分片、手动提交、空转写、首帧、重复、乱序、两种打断、迟到、跨连接、限流、过期和断线。给入 100 ms 音频并标记只听到 1200 个 24 kHz 采样，截断指令为 50 ms，旧队列已清空。这仅验证计算与发包顺序。尚未验证硬件实际停播、真实事件顺序、鉴权、首声、速度、质量和账单。下一步 C03。
