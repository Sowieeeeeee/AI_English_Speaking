# C16 · 实时模型可切换与陪练架构决策

2026-12-21，北京时间。此项把实时模型选择放到 FastAPI 网关，手机端只选择本次会话的供应商和模型标识，不携带供应商密钥。默认仍使用已验证的兼容模式，Qwen Audio Realtime 作为可选路径。

## 已实现的选择范围

- `pipeline / pipeline-asr-llm-tts`　现有 ASR → LLM → TTS 话轮。它保留当前会话落库、复盘、资料选段和 16 kHz 手机播放协议，作为回退基线。
- `qwen_audio / qwen-audio-3.1-realtime-flash`　服务端 WebSocket 全链路，输入 16 kHz PCM16，输出 24 kHz PCM16。网关将输出重采样为手机现有的 16 kHz PCM16，再复用现有 `ready`、`transcription_final`、`reply_text`、`reply_audio` 和 `turn_complete` 事件。
- 另外列出同一协议支持的 3.1 Plus、3.0 Flash 和 3.0 Plus，只有在账号和地域已开通时才应选择。列表不会返回 Key。

## 选择理由

当前 APP 的移动端已经完成本地录音、自动判停、插话清理、PCM16 播放、SQLite 话轮状态和 FastAPI WSS 网关。先在网关做适配可以保持移动端协议和数据库结构稳定，也能把长期 Key 留在服务端。Qwen Realtime 3.1 Flash 适合降低服务端串行 ASR、LLM、TTS 的等待时间，且支持手动提交和服务端 VAD。

本次默认使用 `push_to_talk`，因为当前手机端在本地判停后发送 `commit`，可以准确复用现有话轮边界。`REALTIME_TURN_DETECTION=server_vad`、`smart_turn` 或 `smart_turn_v2` 作为后续真机对照项，不在没有真机证据时把自动判停标成通过。

## 配置

```dotenv
REALTIME_PROVIDER=pipeline
REALTIME_MODEL=qwen-audio-3.1-realtime-flash
REALTIME_API_KEY=
REALTIME_BASE_URL=wss://<workspace>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime
REALTIME_WORKSPACE_ID=
REALTIME_VOICE=longanqian_v3.1
REALTIME_TURN_DETECTION=push_to_talk
```

`REALTIME_API_KEY` 为空时，网关按现有兼容配置复用 `LLM_API_KEY` 或 `ASR_API_KEY`。`REALTIME_BASE_URL` 为空时从现有业务空间地址推导官方 WebSocket 主机。手机端通过 `GET /api/realtime/options` 读取可选项，并在 `POST /api/session/start` 发送本次选择。

## 验证边界

- 已完成代码级 endpoint、配置、模型选择、24 kHz→16 kHz 重采样和移动端请求脱敏测试。
- 已完成 1 次经过 FastAPI 网关的真实 Qwen Audio Realtime 单轮请求，收到转写、回复文字、回复音频和 `turn_complete`。详见 [C16b 真实冒烟记录](C16-20261222-qwen-realtime-smoke.md)。这不覆盖账单、手机首声、声学质量或多轮稳定性。
- 当前手机播放器仍在收到 `turn_complete` 后开始播放完整队列。Qwen 音频已按帧转发到网关，但端到端首声优化需要后续真机测量，不提前宣称已经完成。

## 官方协议依据

- [Qwen-Audio-Realtime WebSocket 接入](https://help.aliyun.com/en/model-studio/audio-realtime-websocket-access)
- [Qwen-Audio-Realtime 客户端事件](https://help.aliyun.com/en/model-studio/fun-audiochat-client-events)
- [Qwen-Audio-Realtime 服务端事件](https://help.aliyun.com/en/model-studio/qwen-audio-realtime-server-events)
