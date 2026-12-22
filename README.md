# AI 英语口语陪练 (English Speaking Coach)

**产品简介**

提供沉浸式、场景化对话，适合有一定英语基础的学生。
自定义情景： 粤菜馆、咖啡店点单；上传自己的简历进行模拟面试；上传PPT和AI讨论； 和教授office hour。
宗旨： 没有字幕，没有翻译，连贯对话，事后复盘。
如果一开始Mode2：realtime有些困难，请尝试Mode1：Turn-based。

## 手机端开发计划（模型验证阶段）

手机端计划由用户自带模型密钥，在本机管理练习和历史记录。先比较现有 Web 链路、Higgs 和 Qwen 的效果，再选定移动端方案。以下文档用于跟踪开发，当前 Web 版仍按下方说明运行。

- [目标、架构与 17 个开发任务](docs/mobile/PLAN.md)
- [任务进度、人工确认与 Git 存档规则](docs/mobile/TRACKER.md)
- [模型对照实验和真机验收手册](docs/mobile/ACCEPTANCE.md)

## 重构 Web 应用分支

本分支「重构web应用」基于原有语音陪练原型，先完成会话可靠性和模型调用链路的重构。目标是让现有浏览器应用可以继续迭代为可部署的 Web 服务，并为后续全双工语音、VAD、MCP 和模型微调预留稳定接口。

### 本次已完成

- 重写会话存储层，以完整 JSON 快照保存会话、场景设定、上传材料、消息和评分。
- 创建会话、完成话轮和结束会话时自动持久化，恢复会话时恢复材料和场景上下文。
- 使用临时文件加原子替换写入，避免直接覆盖导致半文件。
- 删除会话后清理磁盘记录，旧的自动保存请求不能重新创建已删除会话。
- 为会话读写增加线程内锁和 UUID 校验，避免路径穿越和同一进程内的并发写入冲突。
- 抽出 ASR、LLM、TTS 的统一模型接口和对话话轮编排服务。
- 防止同一会话同时处理多个话轮，模型失败时不保存半条对话，支持用户重试。
- TTS 失败时保留文字回复，并继续使用浏览器语音回退。
- Whisper 模型名改为配置项 WHISPER_MODEL，便于接入兼容的自定义推理服务。
- 前端结束练习时阻止旧请求继续写入，删除历史记录时同步清理当前页面状态。
- 测试使用临时会话目录并清空模型密钥，避免测试触碰真实用户数据或云端服务。
- 当前回归测试结果为 90 passed。测试使用 MOCK 模式，未调用真实模型服务。

### 本阶段已加入的全双工原型

### 后续工作

- 实时模式新增 WebSocket 端点 `/api/realtime/{session_id}`。
- 浏览器持续保持麦克风流，启用 `echoCancellation`、`noiseSuppression`、`autoGainControl` 和单声道采集。
- 通过 AudioContext 持续发送 16 kHz PCM 音频帧，不再等待整句话录制完成后才建立连接。
- 用户开口时立即停止当前浏览器 TTS 播放，并发送 `speech_started` 事件取消旧话轮。
- 服务端支持 `speech_started`、`commit`、`cancel`、`close` 命令，以及 `transcription_final`、`reply_text`、`reply_audio`、`turn_complete` 等事件。
- 旧话轮在 ASR、LLM 或 TTS 阶段返回时会检查 generation，过期结果不会写入会话。
- 当前原型的 WebSocket 话轮暂时复用现有整段 ASR provider，云端实时 ASR provider 将在后续阶段接入。
- 当前测试结果为 `93 passed`，其中包含 WebSocket 连接、PCM 提交、取消和无效会话测试。

回声消除依赖浏览器和设备的 WebRTC 音频处理能力。建议先使用耳机和笔记本扬声器分别测试，再根据 `MediaStreamTrack.getSettings()` 检查实际启用状态。持续音频传输和实时 ASR 接通后，才能进一步评估扬声器模式下的打断质量。

#### USB 带麦耳机测试

页面的 `Microphone input` 下拉框会列出浏览器识别到的音频输入设备。插入带麦耳机后，点击 `Refresh`，选择耳机麦克风，再开始练习。这个选择同时用于 Turn-based 录音和 Realtime 实时 PCM 采集，并保存在当前浏览器的本地存储中。

首次使用时，浏览器可能在授权前隐藏设备名称。先允许麦克风权限，再结束当前练习并刷新设备列表即可看到耳机名称。练习中的设备选择会锁定，避免音频流中途切换造成话轮中断。

启动后，页面会显示浏览器实际应用到音频轨道的设备名、采样率、声道数、AEC（回声消除）、降噪和 AGC（自动增益）状态。若选中的耳机被拔出，下一次启动会自动回退到系统默认麦克风，并提示重新选择设备。

建议使用带麦耳机配合耳机输出进行全双工测试。USB 麦克风改善收音距离和信噪比，但回声消除仍由浏览器、声卡驱动和扬声器布局共同决定。

#### P1：服务化基础

- 增加用户身份、会话所有权和多用户访问控制。
- 将 JSON 会话存储迁移到 SQLite 或 PostgreSQL，并将音频放入对象存储。
- 增加请求超时、取消、重试边界、速率限制、结构化日志和模型耗时指标。
- 为 ASR、LLM、TTS 建立 provider contract test，并补充真实音频和浏览器端测试。

#### P2：语音与工具能力

- VAD 分段。引入可调阈值、前置缓冲、最短和最长话轮、噪声校准，并保存原始音频与语音时间轴。
- 全双工对话。持续采集麦克风音频，使用回声消除和流式 ASR 返回中间转写。用户插话时停止 TTS、取消旧回复，再根据最终转写生成新回复。
- 低延迟生成。在中间转写稳定后提前生成回复草稿，句尾确认后再播放。转写改变时丢弃旧草稿，避免把不完整内容播给用户。
- MCP 工具。由后端作为 MCP 客户端完成工具发现、参数校验、调用、结果回填和错误处理。首批可接入查词、材料检索和学习记录查询。
- 评分升级。保留原始录音、停顿和词级时间戳，区分文本表达、流利度和发音评价。

#### P3：模型训练

- Qwen 对话模型 LoRA，用于优化教学风格、追问策略、纠错方式和工具调用。
- Whisper 或 Qwen-ASR 微调，用于改善目标口音、噪声环境和英语专业词识别。
- 建立按说话人和场景隔离的训练集、验证集和测试集，记录 WER、教学质量、工具调用正确率和延迟。
- 将训练模型作为独立推理服务部署，并保留模型版本和回滚能力。

全双工、模型训练和数据标注不属于本次已完成范围。已有项目仍然是整句上传、ASR、LLM、TTS、播放的半双工链路。升级全双工不只需要更强模型，还需要持续音频传输、端点检测、回声处理、请求取消和播放队列协同。

**Demo 视频**

通过网盘分享：`AI_English_DEMO.mp4`（约 12 分钟）

- 链接：<https://pan.baidu.com/s/1myWbxYtMnloqdjJMyhpsNw>
- 提取码：`svgj`

## 快速开始

### 1. 配置 API

**环境要求：** Python 3.11+

在项目根目录新建 `.env`，按下面的模板填入**你自己的**百炼 API Key（`.env` 勿提交 Git）：

```powershell
New-Item .env -ItemType File
```

```bash
touch .env
```

当前模板如下：

```env
# 通义千问语音识别（百炼 DashScope）
MOCK_MODE=false

# LLM (dialogue, correction, summary) — PR3 可填同一百炼 Key
LLM_API_KEY=
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen-plus

# ASR — 通义千问 Qwen3-ASR-Flash
ASR_API_KEY=
ASR_PROVIDER=qwen
ASR_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
ASR_MODEL=qwen3-asr-flash

# TTS (text to speech)
TTS_API_KEY=
TTS_BASE_URL=

# Realtime gateway model selection
REALTIME_PROVIDER=pipeline
REALTIME_MODEL=qwen-audio-3.1-realtime-flash
REALTIME_API_KEY=
REALTIME_BASE_URL=wss://<业务空间ID>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime
REALTIME_WORKSPACE_ID=
REALTIME_VOICE=longanqian_v3.1
REALTIME_TURN_DETECTION=push_to_talk
```

#### 方式 A：本地体验（无需 API Key）

把 `.env` 里的 `MOCK_MODE` 改为 `true`，不填任何 Key；ASR / LLM / TTS 均走 MOCK，可直接进入第 2 步启动。

#### 方式 B：百炼云端（推荐，完整体验）

1. 打开 [阿里云百炼控制台](https://bailian.console.aliyun.com) 创建 API Key。
2. 保持 `MOCK_MODE=false`，在 `ASR_API_KEY` 填入完整密钥。表格中的数字 ID 和带星号的展示值都不能用于鉴权。
3. 将同一地域、同一业务空间的 OpenAI 兼容 Base URL 填入 `ASR_BASE_URL`。北京专属地址形如 `https://<业务空间ID>.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`。程序会补上 `/chat/completions`。上面的通用域名仍可用于存量配置。
4. `LLM_API_KEY`、`TTS_API_KEY` 可留空，会自动复用 `ASR_API_KEY`。
5. 保存后启动或重启服务。`/api/health` 用于核对本机读取的配置，验证上游识别还要检查真实请求是否返回非空文本。

联网手机可在设置页切换 `pipeline` 和 Qwen Audio Realtime。网关默认使用 `pipeline`，选择 `qwen_audio` 时使用 `qwen-audio-3.1-realtime-flash` 并把 Qwen 的 24 kHz 音频转换为手机当前的 16 kHz PCM16 协议。长期 Key 只放在 FastAPI 服务端，手机构建参数只包含 `COACH_BACKEND_URL`。

> **安全提示：** 切勿将真实 API Key 写入 README、文档或提交到 Git。`.env` 已在 `.gitignore` 中忽略。  
> 通义 ASR、LLM、TTS 可共用同一百炼 Key。扫描 PDF/图片如需 OCR，可在 `.env` 追加 `OCR_API_KEY=`（同样可复用 ASR Key）。  
> 其他 Whisper 兼容 ASR 见 [pr-qwen-asr.md](docs/pr-qwen-asr.md)。

| 现象 | 处理 |
|------|------|
| 仍显示 MOCK | 确认 `MOCK_MODE=false`、`ASR_API_KEY` 已填 |
| ASR/LLM 502 | 检查密钥、余额、模型授权及 Base URL 所属地域。ASR 支持[工作空间专属域名和 DashScope 通用域名](https://help.aliyun.com/zh/model-studio/regions) |
| TTS 无声音 | 确认 `TTS_API_KEY` 或 `ASR_API_KEY` 有效；或暂用浏览器朗读兜底 |
| 上传 PDF 无文字 | 在 `.env` 增加 `OCR_API_KEY=`（可复用 ASR Key）；扫描件自动 OCR，单文件 ≤10MB |

### 2. 启动程序

**Windows（PowerShell）：**

```powershell
cd <你的项目目录>
.\run.ps1
```

**macOS / Linux：**

```bash
cd /path/to/AI_English
bash run.sh
```

`run.ps1` / `run.sh` 会自动创建虚拟环境、安装依赖并启动服务。

浏览器打开：**http://127.0.0.1:8000**

- 选场景（含 Custom）→ 可选上传资料 → 选模式 → **Start practice**
- API 文档：http://127.0.0.1:8000/docs
- 修改 `.env` 后需 **Ctrl+C** 停止服务，再重新运行 `run.ps1`

**开发 / 测试（可选）：**

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
```

## 功能状态（当前）
第一次上传的版本将pr-01到pr-03合并上传，后续的内容在此版本上逐渐更新。
| 功能 | 状态 |
|------|------|
| 一键启动（FastAPI + 静态页） | ✅ PR-01 |
| 场景列表 / 会话开始与结束 | ✅ PR-01 |
| 按住录音 → ASR 英文转写 | ✅ PR-02 |
| 用户录音回放 | ✅ PR-02b |
| 通义 Qwen3-ASR / Whisper / MOCK | ✅ PR-02 |
| 场景化 LLM 多轮英语回复 | ✅ PR-03 |
| CosyVoice TTS 朗读 AI 回复 | ✅ PR-03b |
| 双模式：一问一答 / 实时对话 | ✅ PR-04 |
| 实时模式动态开场与子情景 | ✅ PR-04b |
| 场景材料上传（简历/菜单/会议等） | ✅ PR-04c |
| 扫描 PDF / 图片 OCR 解析 | ✅ PR-04d |
| 自定义场景（描述驱动） | ✅ PR-05 |
| 自定义场景 + 可选资料上传 | ✅ PR-05b |
| 右侧原文件资料预览面板 | ✅ PR-05c |
| 生动教学语气 + 语音无 LaTeX + 上传 10MB/8k 字 | ✅ PR-05d |
| 自定义引导式短回复（少说多问） | ✅ PR-05f |
| 体感速度优化（turbo / excerpt 瘦身） | ✅ PR-05e |
| 多页 PDF 结构化（按页 + 标题 + 提问引用） | ✅ PR-05h |
| 语音友好公式与符号（TTS 朗读修复） | ✅ PR-05i |
| 多轮对话记录与质量评分 | ✅ PR-06 |
| 逐条回放、记录管理、自动保存/恢复 | ✅ PR-06b |
| 语法纠正、中文检测、成长激励、口语总结 | ✅ PR-06c |
| PPTX 解析 / 场景模板与历史 | 🔜 PR-04e / PR-05g |

## PR 路线图

大版本按能力域划分；小版本（`b`/`c`…）为同一大版本内的增量 PR，Git 分支多为 `feat/pr-XX-…`。

### PR-01 · 脚手架与架构

| 小版本 | 内容 | 文档 |
|--------|------|------|
| — | 单进程 FastAPI + 静态前端、场景目录、会话存储 | [pr-01-architecture.md](docs/pr-01-architecture.md) |

### PR-02 · 语音输入（ASR）

| 小版本 | 内容 | 文档 |
|--------|------|------|
| PR-02 | 按住说话、音频上传、`POST /api/dialogue`、MOCK/Whisper ASR | [pr-02-voice-asr.md](docs/pr-02-voice-asr.md) |
| PR-02b | 用户气泡「回放」本地录音 | [pr-02b-playback.md](docs/pr-02b-playback.md) |
| （补充） | 通义千问 Qwen3-ASR-Flash 接入 | [pr-qwen-asr.md](docs/pr-qwen-asr.md) |

### PR-03 · 智能对话（LLM + TTS）

| 小版本 | 内容 | 文档 |
|--------|------|------|
| PR-03 | 场景化多轮 LLM 回复、history + `prompts/{scenario}.txt` | [pr-03-llm-dialogue.md](docs/pr-03-llm-dialogue.md) |
| PR-03b | 百炼 CosyVoice TTS 自动朗读；浏览器 TTS 兜底 | [pr-03b-tts.md](docs/pr-03b-tts.md) |

### PR-04 · 沉浸练习（模式 / 开场 / 材料）

| 小版本 | 内容 | 文档 |
|--------|------|------|
| PR-04 | **Turn** 一问一答 vs **Realtime** 实时连续对话；会话 transcript | [pr-04-turn-and-realtime-modes.md](docs/pr-04-turn-and-realtime-modes.md) |
| PR-04b | 实时模式随机子情景 + LLM 动态开场（环境仅屏幕展示） | [pr-04b-dynamic-scene-opening.md](docs/pr-04b-dynamic-scene-opening.md) |
| PR-04c | 按场景上传 TXT/PDF/图片；材料驱动子情景；注入 LLM | [pr-04c-context-upload.md](docs/pr-04c-context-upload.md) |
| PR-04d | 无文字层 PDF、图片 → Qwen-VL-OCR 回退 | [pr-04d-ocr-context-parsing.md](docs/pr-04d-ocr-context-parsing.md) |
| PR-04e | PPTX 解析（规划） | — |

### PR-05 · 自定义场景与体验

| 小版本 | 内容 | 文档 |
|--------|------|------|
| PR-05 | 第四场景 `custom`：用户描述生成情景与开场 | [pr-05-custom-scenario.md](docs/pr-05-custom-scenario.md) |
| PR-05b | 自定义场景支持可选参考资料上传 | [pr-05b-custom-scenario-upload.md](docs/pr-05b-custom-scenario-upload.md) |
| PR-05c | 选文件后右侧等大面板预览原始 TXT/图/PDF | [pr-05c-context-material-panel.md](docs/pr-05c-context-material-panel.md) |
| PR-05d | 生动教学 + 语音无 LaTeX + 上传 10MB/8k 字（teaching 全局，05f 收窄为仅 custom） | [pr-05d-vivid-teacher-spoken-replies.md](docs/pr-05d-vivid-teacher-spoken-replies.md) |
| PR-05f | custom 默认 15–25 词引导提问；why/mean 单轮 40 词；自动 TTS | [pr-05f-custom-elicitation.md](docs/pr-05f-custom-elicitation.md) |
| PR-05e | 对话 turbo、excerpt 瘦身、开场减负 | [pr-05e-latency-optimization.md](docs/pr-05e-latency-optimization.md) |
| PR-05h | 多页材料按页存储、标题/小节 outline、提问引用位置 | [pr-05h-structured-material.md](docs/pr-05h-structured-material.md) |
| PR-05i | TTS 友好：去 Markdown/Unicode 数学符、条件概率口语化 | [pr-05i-speech-friendly-formulas.md](docs/pr-05i-speech-friendly-formulas.md) |
| PR-05g | 场景模板 / 练习历史保存（规划） | — |

### PR-06 · 对话记录与复盘

| 小版本 | 内容 | 文档 |
|--------|------|------|
| PR-06 | 会话持久化（`sessions/{id}.json`）；LLM 5 维评分（语法/流利度/相关性/词汇量/综合 + 改进建议）；`GET /api/sessions` 列表；`GET /api/session/{id}/summary`；前端评分面板 + 历史列表 | [pr-06-history-and-scoring.md](docs/pr-06-history-and-scoring.md) |
| PR-06b | 逐条回放（浏览器 speechSynthesis）+ 整体顺序回放；记录管理（按场景筛选、删除、复制文本）；每轮自动保存 + 30s 定时器兜底；断点恢复（刷新后提示继续未完成会话）；`DELETE /api/sessions/{id}`；`POST /api/session/{id}/autosave` + `/resume` | [pr-06b-replay-management-autosave.md](docs/pr-06b-replay-management-autosave.md) |
| PR-06c | 语法纠正（grammar < 6 给出修正句）；中文检测惩罚（中英混杂强制低分）；成长激励（🌱🌿🌳🏆 等级 + 🔥 连续天数 streak）；口语化 AI 总结 + 🔊 播放；场景高频关键词 5-7 个 | [pr-06c-correction-growth-summary.md](docs/pr-06c-correction-growth-summary.md) |

### Git 分支栈（参考）

```text
master
 └── feat/pr-06-history-and-scoring         (多轮记录 + 评分)
      └── feat/pr-06b-replay-management-autosave  (回放 + 管理 + 自动保存)
           └── feat/pr-06c-correction-growth-summary  (纠正 + 成长 + 总结) ← current
```

## 项目结构

```text
backend/app/     # FastAPI、业务逻辑、prompts
frontend/        # 英文 UI、录音、实时 VAD、资料面板
tests/           # pytest
docs/            # PR-01～PR-05 设计文档（pr-*.md）
```

## Demo 视频

`AI_English_DEMO.mp4`（约 12 分钟）— [百度网盘](https://pan.baidu.com/s/1myWbxYtMnloqdjJMyhpsNw)，提取码：`svgj`

## License

MIT（可按赛题要求调整）
