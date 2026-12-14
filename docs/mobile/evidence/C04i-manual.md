# C04i · BosonAI 与千问实时语音手动单轮

2026-12-14 20:14–20:19 北京时间。起点 `e0b43be`，范围 [G1-01-BC](../G1-PILOT.md) 和 [G5-01](../TRACKER.md#approvals)。使用 Windows 开发机、冻结合成英语、每条新建 WebSocket、程序在标注句尾提交。两路均返回真实音频并在本机流式播放。建议下一轮优先验证 BosonAI 的自然交谈能力，保留千问作同样本对照。暂不做正式选型。

## 唯一同句对照

[样本 2](C04b-samples.md)为点餐句，两家收到同一段 3,500 ms 的 16 kHz 单声道 PCM 和同一条简短英语追问指令。计时从输入音频的最后一个有效采样点算起。建连发生在输入前，未计入首声。

- **B · Higgs Realtime 1.5**　连接到配置就绪共 1,396 ms。句尾后约 266 ms 收到提交确认，811 ms 收到首包，817 ms 送入音频回调，**927 ms** 估算首声。回复音频长 2.77 秒。
- **C · Qwen3.8 Omni Flash Realtime**　连接到配置就绪共 2,267 ms。句尾后约 434 ms 收到提交确认，1,791 ms 收到首包，1,804 ms 送入音频回调，**1,993 ms** 估算首声。回复音频长 7.36 秒。

这一句 B 比 C 早约 1,066 ms 出声。两家实际回答的长度不同，网络状态也可能不同。C 只有一条，不能据此推断平均速度或稳定性。[A 基线](C04h-pilot.md)第 2 条仅测过识别，另有第 8 条整段播放的估算首声 8,974 ms。A 包含自动判停等待、不同模型和播放器，不能直接按倍数比较。

## 全部试次

B 使用 10 个名额，其中 1 次配置检查未通过，9 次发送音频并收到完整响应。成功发送的 9 条首声为 883–1,516 ms，6 条在 1 秒内。按[验收手册](../ACCEPTANCE.md#d2)的最近秩法，P50 为 928 ms，P95 为 1,516 ms。此处 P95 就是本批最大值。建连到就绪中位数 1,233 ms，最慢 3,966 ms。建议进入练习页面时提前建连，单独监测首次等待和后续交谈。C 使用 1 个名额并成功，未计算分位数。

B 第 1 次收到 `session.created` 后，本地对自动判停、额外转写及工具的联合检查未通过。该次只发了固定配置和虚构指令，没有发送音频、提交或请求回复。原记录无法定位是哪一个字段。人工检查后将该次标为无音频输入，预留不退，用量保持空值。第 2 次起明确将转写设为空，区分空配置和启用模型，分别记录三项检查结果。未重发第 1 条。C 选择了 B 第一个完成回复的样本 2，保持同句可比。

[脱敏记录](C04i-manual.json)中 `open_ms`、`ready_ms`、`connection_ms` 分别从发起连接算到握手完成、可以录入、连接关闭。其余事件从音频输入开始计时。`first_voice_ms = play_ms − input_ms`，`input_ms` 同时是标注句尾。采用 100 ms 分块实时输入，最后一块按实际长度发送。第 10 条计时器比标注时间早约 6.7 ms 唤醒，全部语音采样均已发送。归档后代码增加了发送前复查时钟及在完成事件后立即排空尾帧的处理，仅离线回归，未重跑真实请求。

输出使用 24 kHz 单声道 PCM16，按 10 ms 窗口检查均方根音量是否超过 0.016。以 [PortAudio 回调时间](https://python-sounddevice.readthedocs.io/en/latest/api/streams.html)估算声卡播放首个有声窗的时间。没有麦克风回录。B 的 `starved_ms` 为 110–1,000 ms，表示首次写入后队列不足一个输出块时填零的累计时长，含尾帧等待和关闭连接期间的空档。底层报告的输出下溢为 0。现有指标不能证明实际听感流畅。

## 数据、计费与边界

- B 只连接[官方地址](https://docs.boson.ai/models/higgs-realtime/guides/connections-and-sessions)，关闭推理和自动判停，回复上限 512。9 次 [response.done](https://docs.boson.ai/api-reference/realtime/server-events) 合计输入 430 Token、缓存 0、输出 994 Token。按[公开单价](https://docs.boson.ai/pricing)估算已报告部分约 0.00480 美元，未计税、取整或未返回用量。账本保留 10 × 0.025 美元。实际处理地域、输入硬上限未确认，用户明确接受此项不确定性。
- C 只连接[北京专属地址](https://help.aliyun.com/zh/model-studio/omni-realtime-websocket-access)。关闭自动判停，[max_tokens](https://help.aliyun.com/zh/model-studio/client-events) 设为 256，只控制返回长度。输入文本 707、音频 28 Token，输出文本 25、音频 92 Token。按[北京定价](https://help.aliyun.com/zh/model-studio/qwen3-8-omni-flash-realtime)估算约 0.00245 元。仍全额保留 2.27 元，3 元预算余量不够再预留一次。
- 两路均不等待实际账单，全部结算字段为空。未调整账户设置或写入余额，没有保存音频、密钥、工作空间、指令回显、对话文本或原始响应。不同币种单独统计。没有重试、续连、额外转写或第二轮请求。
- 第 6、7 条保留句内停顿，程序等完整句尾才提交。第 8–10 条只取第一句。没有测试自动判停、打断、附和、教学质量、真机及移动端密钥安全。正式组、G2 实施、追加付费试验均未开始。

## 离线复核

在项目根目录执行下列命令可按路复算成功数和句尾到首声的中位数。逐条检查可使用[配置和账本回归](../../../tests/test_realtime_manual.py)。两路预检均显示本轮次数已到上限。

```powershell
.\.venv\Scripts\python.exe -c "import json,statistics,pathlib; rows=json.loads(pathlib.Path('docs/mobile/evidence/C04i-manual.json').read_text('utf8')); print([(k,len(group),len(ok),statistics.median(ok)) for k in 'BC' for group in [[r for r in rows if r['route']==k]] for ok in [[r['first_voice_ms'] for r in group if r['status']=='ok']]])"
```

实时相关 125 项、全套 Python 229 项、前端 4 项及 `pip check` 通过。保留既有测试客户端弃用警告。开发机忽略目录内的账本核对了 11 条连接记录、每笔预留及 10 条实际回复的用量。
