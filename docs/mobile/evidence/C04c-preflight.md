# C04c · G1 首例准入检查

2026-12-14，G1-01 / G5-01，起点 `d8d9aa1`。本次仅完成工程检查。真实请求 0，真实音频外发 0，费用人民币 0 元、美元 0 元，C04 待补测。每路 10 个试次均未消耗。有效期截止 2026-12-15 15:25 北京时间。

## 执行结果

运行 `.\.venv\Scripts\python.exe -m experiments.realtime.pilot --live G1-01`。程序在发起请求前返回状态码 2，未产生预留或本地账本。执行时项目无 .env，进程未取得指定测试凭证。未使用其他应用或项目的 Key。已复核[百炼公开单价](https://help.aliyun.com/zh/model-studio/model-pricing)和 [Boson 价目](https://docs.boson.ai/pricing)，公开报价不能代替个人账户的实价和账单。

- **A 暂停**　缺百炼北京专用测试 Key，未核到账户实价和含税上限。账号持有人在本机配置凭证后，执行者核对价格和额度再跑第一例。识别与对话走 [HTTP](https://help.aliyun.com/zh/model-studio/qwen-asr-api-reference)，语音合成走 [CosyVoice WebSocket](https://help.aliyun.com/zh/model-studio/cosyvoice-websocket-api)。每阶段一次，不重试，输入和费用检查失败就停。实验按固定指令使用完整 PCM 返回后播放，原 Web 使用 MP3，不能将播放开销直接等同于浏览器。未在真实账号验证返回字段、模型版本、音频格式或收费。
- **B 暂停**　缺专用测试凭证。公开资料尚不能确定 api.boson.ai 对本次请求的实际处理地域，也未能证明输入用量上界或对应的账户硬限额。需要供应商或有效账户资料确认。未尝试建连、充值、改限额或替用户创建服务。
- **C 暂停**　缺北京专用测试 Key 和工作空间，未核到账户实价。[客户端事件](https://help.aliyun.com/zh/model-studio/client-events)描述了语义判停自动回复，未查到安全限定单次生成的配置。每次需预留 2.27 元，两次需 4.54 元，超出单路 3 元额度。900 ms 停顿还可能把一句切成两次输入。在确认服务端限制前不发包，不擅自改用手动提交或加预算。

## 证据与边界

[首例入口](../../../experiments/realtime/pilot.py)和[分币种账本](../../../experiments/realtime/pilot_budget.py)按白名单、有效期、序号、次数和预留金额检查。账本只有试次及金额，按百万分之一货币单位存整数，保持到核账。A 首例占 0.10 元预留，同一工作副本重启不重复发起。当前只开放 A 首例，余下批次在首例核账后再接入。B、C 仍只有离线适配和准入检查。

Windows，Python 3.12.10。`pytest -q tests -k realtime` 通过 82 项，`pytest -q` 通过 171 项，Node 前端通过 4 项。`pip check` 通过。原测试客户端保留一条弃用警告。测试期间模拟支出曾触发 C 第四轮停止，确认是 3 元预算不足下一次 2.27 元预留。分别验证超限停止和低消耗情况下 10 次用满，未放宽预留。

[自动测试](../../../tests/test_realtime_pilot.py)为开发机隔离的 FastAPI 会话注入模拟 HTTP 和 WebSocket 响应，验证全链路调用顺序、账本重启、金额与币种、过期、失败、脱敏和禁止重复发送。未测真实供应商、声学首声、打断速度和教学质量，不作模型排名。
