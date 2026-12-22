# C16b · Qwen Audio Realtime 网关真实单轮冒烟

2026-12-22 17:47（北京时间）。在本地 FastAPI 网关执行 1 次真实 Qwen Audio Realtime 单轮验证。供应商为 `qwen_audio`，型号为 `qwen-audio-3.1-realtime-flash`，输入是本机合成的英文 PCM16，未使用真人录音或个人资料。只发送一次 `commit`，没有自动重试。

## 结果

- `/api/health` 返回 `status=ok`，`/api/realtime/options` 返回 `pipeline` 和 Qwen Audio Realtime 选项，未返回凭证。
- 网关成功建立上游 WSS，收到 `ready`、`turn_started`、`transcription_final`、多帧 `reply_audio`、`reply_text` 和 `turn_complete`，没有收到错误事件。
- 合成输入的转写为 `Could I have a bowl of tomato soup without cream, please?`。
- 模型回复文字为 `Sure, a bowl of tomato soup without cream coming right up. Would you like some bread on the side?`。
- 从本地 WebSocket 建连开始到 `turn_complete` 约 3,164 ms。这个时间包含本地网关和公网请求，不是手机端首声延迟或声学指标。
- 上游 24 kHz PCM16 音频经过网关重采样后以现有 16 kHz PCM16 手机事件转发。测试结束后删除了临时会话文件，没有保存原始音频或凭证。

## 边界

- 这次只证明后端真实鉴权、协议映射、转写、文字回复、音频转发和会话收尾可以连通。
- 没有验证 Android 麦克风、扬声器、耳机、蓝牙、锁屏、来电、网络切换、首声时间或多轮稳定性。
- 没有核对供应商账单或单次实际费用。C14 HTTPS 构建、Android 真机验收和 iOS C15 仍然阻塞发布候选结论。

\n