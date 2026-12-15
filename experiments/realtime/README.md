# 语音实验 · 离线复现

[开发方案](../../docs/mobile/PLAN.md) · [验收与指标定义](../../docs/mobile/ACCEPTANCE.md#d1) · [授权记录](../../docs/mobile/TRACKER.md#approvals)

在仓库根目录运行。以下离线命令不读取模型凭证或个人会话，不打开麦克风。需要项目的 Python 环境和 Node.js。仅[独立 G1 入口](#g1)具备显式联网选项。Windows PowerShell 示例见下。

```powershell
.\.venv\Scripts\python.exe -m experiments.realtime --simulate 10
.\.venv\Scripts\python.exe -m experiments.realtime --simulate 100 --units 8
.\.venv\Scripts\python.exe -m experiments.realtime --simulate 10 --raw | .\.venv\Scripts\python.exe -m experiments.realtime --recompute
.\.venv\Scripts\python.exe -m pytest -q tests -k realtime
node --test tests/realtime-benchmark.test.cjs
.\.venv\Scripts\python.exe -m pytest -q
```

## 样本与时钟

[样本 v1](samples.py) 种子为 20261214，序号 1–5 是普通话轮，6–7 在中间停顿 400 / 900 ms，8–9 为主动插话，10 为短附和。100 例按同一结构循环十组，长度由种子决定。每帧 20 ms，16 kHz 单声道 PCM16 小端，共 640 字节。方波和静音只用于离线逻辑测试。真实实验前另行冻结合成英语、标注、材料和模型配置。

`--simulate` 在 A 的报告格式中填入已知相对时间和预设观察值，不执行 Web 录音或任何模型。例 7 的提前回复和固定的停播耗时用于校验公式，不能用来排名或判断达标。`--units` 为整数模拟额度，每次预留 1，少于 1 即停。它不代表金额。真实实验还须按各自币种、请求、时长与实际可控的上限单独执行预算检查。

`--raw` 输出 JSON 数组，`--recompute` 从标准输入校验并重算。每行采用 [Trial](measure.py) 白名单，同一数组只含一种路线 A/B/C、一类来源、同一实验条件和唯一序号。来源为 synthetic（预设）、player_estimate（播放器估算）或 acoustic（声学回录）。时间单位为毫秒，每行内部使用同一单调时钟，跨进程只传耗时。禁止追加文本、凭证、音频、会话 ID 和自由格式错误消息。无效输入仅显示通用错误。

- `sample / kind / status / end_ms` 为编号、类别、结果和语音结束时刻。失败、取消和超时留在总分母。未观测字段留空，成功的普通与停顿样本须有 `rx_ms / play_ms`。可选 `commit_ms` 记录提交点。10 秒起计超时。分位数按最近秩计算。
- `interrupt_ms / stopped_ms` 为打断起点和末次可听点。`premature / false_stop` 分别标明抢话和误停，汇总同时给出可观察的样本数。缺测另列，正式组分母不足不能验收。
- `asr_ms / llm_ms / tts_ms` 是 A 的服务端耗时。真实报告另记设备、网络、冷热连接、计费与人工复核。各条链路不能把这一组字段缺失算作零。

## Web 对照 A

默认页面和 WebSocket 均关闭测量。仅在已获准的测试会话用 `?benchmark=1` 打开页面，实时模式才会向原连接请求阶段耗时。`window.VoiceBenchmark.report()` 返回本页最近 100 个已结束的普通话轮快照。观测器不上传、不持久化。原应用自身的音频传送、文字存储、使用真实配置时的计费行为仍然存在，勿用此开关代替隔离测试。浏览器调试接口只提供普通话轮估算，不能代替标注停顿或打断实验。

音量阈值 0.016、最短语音 300 ms、静音 700 ms 保持原值。页面以第一帧静音回调近似句尾，接收完整音频后，以 Web Audio 的 `start` 或媒体元素 `playing` 近似出声。音频设备排队、帧内偏移和首部静音会带来偏差。空音频、模拟回复、断线、取消和超时不算成功样本。浏览器合成兜底不计入模型首声。可在 [配置](../../backend/app/config.py) 核对默认识别 qwen3-asr-flash、对话回退 qwen-turbo、合成 cosyvoice-v3-flash。当前离线测试仅跑模拟模型。

<a id="g1"></a>

## G1 专用检查和单次执行

Windows、Python 3.12、PowerShell 7、Microsoft Zira Desktop。按路线与模式匹配实验批次，过期后停止读取凭证。下面的命令预检 [G1-04](../../docs/mobile/G1-OMNI.md)，不发包。

```powershell
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route D --mode transcript --sample 2 --beijing-rates-verified
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route D --mode coach --sample 7 --beijing-rates-verified
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route C --mode bounded --sample 7 --beijing-rates-verified
```

实验只从本机进程或项目根已忽略的 `.env` 读取设置。A、C、D 用 `G1_DASHSCOPE_API_KEY`。默认只读取专用测试密钥。经账号持有人同意共用应用的测试 Key 时，可显式填写 `G1_DASHSCOPE_API_KEY=${ASR_API_KEY}`。留空不会自动读取应用凭证。请勿在命令行、聊天、截图、日志或 Git 中放入密钥。

北京专属地址格式为 `https://<业务空间ID>.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`。将完整地址填在 Web 配置 `ASR_BASE_URL`，只将主机名第一个点之前的部分填入 `G1_DASHSCOPE_WORKSPACE_ID`。C 必须填写业务空间 ID。数字密钥 ID、把 URL 填到 Key 栏等错误会在发包前被拦截。B 优先读取 `G1_BOSON_API_KEY`，未填写时读取 `BosonAI_API_KEY`。本地预检不验证账号权限。

### G1-04 普通版与实时版

C 和 D 需要同一个北京业务空间 ID。D 使用 [Omni Flash 普通版](pilot_omni.py)处理单声道 WAV，`transcript` 独立转写并按词核对，`coach` 直接根据音频生成追问，记录文字首段与末段，收齐后由本机语音朗读。D 没有模型音频首包。B、C 的 `bounded` 模式使用本地判停及流式播放，120 ms 音频目标和 80 ms 等待上限分开计量。

本次真实试验逐条附加 `--live G1-04`。不自动重试。B、C、D 分路线记账，同批某一路缺少可信用量时返回 `previous_usage_unverified`，不影响其余路线。未完成响应的 `partial_*` 只供诊断。详见[实测结果](../../docs/mobile/evidence/C04l-omni.md)。

运行 `.\.venv\Scripts\python.exe -m experiments.realtime.endpoint_probe` 可离线复核 18 个新组合的提交位置。新句子只供离线验证，真实入口始终重新核对冻结样本指纹。

### G1-03 可重复小样（历史）

以下命令默认只预检。[G1-03](../../docs/mobile/G1-REPEAT.md) 已到期。原命令显式加上 `--live G1-03` 时曾发送该样本一次，A 和 C 另需 `--beijing-rates-verified`。过期后返回 `outside_approval_window`，不会读取密钥或发送数据。

```powershell
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route B --mode local --sample 7
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route B --mode pause --sample 9
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route C --mode local --sample 7 --beijing-rates-verified
.\.venv\Scripts\python.exe -m experiments.realtime.pilot_natural --sample 6
```

- A 的 `web` 模式使用原 Web 流程，样本 1–9。B、C 默认 `manual`，在标注句尾提交。两路均支持 `local`，按实际到达的 20 ms 帧决定提交时机，插话只在本地触发音量控制，不送第二段到模型。手动和本地模式支持样本 1–10。
- B 的 `semantic` 模式仍用服务端自动判停，限样本 2、6、7、8、9、10，等价于 `pilot_natural` 入口。`buffered` 和 `pause` 都采用本地判停及 400 ms 起播缓冲，分别降低音量和暂停，只用于第 8–10 条的对比。[结果与限制](../../docs/mobile/evidence/C04k-local.md)注明了首声代价和附和误停。
- [新入口](pilot_repeat.py)每次在原 SQLite 文件的 `repeat_attempts` 表写独立序号。同一条可多次执行，无累计次数上限。先预留再连接，异常退出仍保留记录。输出状态与用量，不保存原始对话。`intervention_unverified` 表示无法确认播放重叠，`paused_then_resumed` 表示附和导致暂停后恢复，均不算通过。`attempts` 是本次命令发起的试次数。

### G1-01 与 G1-02 历史入口

先前批次已结束。以下次数和账本状态仅指当时的授权。G1-01 的 A 使用 10 个名额，原 `--live G1-01 --beijing-rates-verified --sample N` 只支持编号 1–6。每次校验[冻结样本](pilot-v1.json)，在 `.g1-pilot/ledger.sqlite` 预留，使用本机进程内的 FastAPI 和独立临时会话。

[首例](../../docs/mobile/evidence/C04d-first-attempt.md)返回 HTTP 400，[一次性重试](../../docs/mobile/evidence/C04e-first-retry.md)已执行并超时。`G1-01-R1` 只允许在账本中仅有 A 首例原始预留时重试 A 第 1 例，使用北京通用域名。两笔分别按 `G1-01` 与 `G1-01-R1` 核账，共用同一路预算和名额。常规试次仍按样本编号顺序执行。

修正配置后，[第 2 条样本的单项识别](../../docs/mobile/evidence/C04f-asr.md)已成功。`G1-01-ASR` 仅用于这次识别，计入 A 的次数与费用。第 1、2 条不得补发。退出码 2 表示未完成。`billing_review_required` 表示按所选授权需要先核账。`held_micros` 是该路线待结算预留合计，单位为对应币种的百万分之一。多条样本待结算时 `sample` 为 `null`。

补充授权 `--live G1-01-A --beijing-rates-verified --sample N` 仅允许 A 从原三笔记录继续，每次完整计入 0.10 元，无须等待账单。预检中的 `next_full_hold_sample` 仅表示账本允许的下一编号，还需确认有效期、当前入口的样本支持和配置。账本不可删除或重置。`ledger.lock` 在执行期间阻止并发，进程异常退出后须先核实进程和预留记录。该参数不用于 B、C。

[分段记录](../../docs/mobile/evidence/C04g-latency.md)分别记录本地证书初始化、HTTP 建连、TLS 握手、写请求和等待响应头。语音合成的建连、任务就绪和首包均相对合成开始，不能相加。转写在内存里与冻结原文做忽略标点和大小写的逐词核对，仅输出布尔值。以 10 ms 窗口、RMS 0.016 估算输出音频开头的静音，播放器调用时间加上这段静音才是估算首声。启动播放器前即超时的试次不得计入首声分布。

第 7–9 条只在 `G1-01-A` 下观测。第 7 条提前提交后按冻结时间送入续说，第 8、9 条在播放器启动后 300、750 ms 送入插话。都不发第二次 `commit`。只有收到停止事件、插话时已有声音且播放器提前结束，才计入有效停播。自然播完的时间不算停播耗时。`a_attempts_used` 达到 10 后预检返回 `attempt_limit_reached`，第 10 条附和缺测。

[第 3–9 条的原始计时字段](../../docs/mobile/evidence/C04h-trials.json)可按[小样报告](../../docs/mobile/evidence/C04h-pilot.md)中的命令离线复算。复算按完整用例判定成功。模型返回语音但插话未停播时，保留播放时间并标记 `error`。

## B、C 手动单轮

[原补充授权](../../docs/mobile/G1-PILOT.md)使用冻结合成英语。以下命令现在按 G1-03 预检手动模式，不打开声卡或连接供应商。

```powershell
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route B
.\.venv\Scripts\python.exe -m experiments.realtime.pilot --route C --beijing-rates-verified
```

G1-01-BC 执行结束时显示 `attempt_limit_reached`。B 已占用 10 个名额，C 已用完获准的 1 次。请勿在另一工作副本重跑。真实实验曾显式指定 `--live G1-01-BC`、路线和样本序号。实验虚拟环境额外安装 [sounddevice](requirements-pilot.txt)，仅使用默认音频输出。离线测试不需要声卡。

[实验入口](pilot_manual.py)固定官方端点，检查手动配置、模型、采样率和输出限制，按标注时间送入首句。等待一次缓冲提交确认，才发一次创建回复。没有探活、重发或续连。只有完成且用量在范围内才能继续。仅配置阶段停止的记录可在人工核实未发送音频和生成请求后用 `acknowledge_unsent` 留痕，不返还名额或推测费用。缺失实际回复用量时禁止继续。C 选择 B 首个通过用量检查的相同样本。

[流式播放器](pilot_player.py)按 10 ms 窗口输出，以送入声卡的时间估算首声。详见[测量口径和脱敏复算](../../docs/mobile/evidence/C04i-manual.md)。不能直接与 A 的自动判停和整段播放结果混合。

## B 自动判停与插话

[G1-02](../../docs/mobile/G1-NATURAL.md)已执行完毕。下面的预检和回归命令不会向模型发包。

```powershell
.\.venv\Scripts\python.exe -m experiments.realtime.pilot_natural
.\.venv\Scripts\python.exe -m pytest -q tests/test_realtime_natural.py
```

G1-02 结束时预检显示 `attempt_limit_reached`，过期后显示 `outside_approval_window`。本批使用同一账本的独立 `natural_attempts` 表，依次预留第 2、6、7、8、9、10 条。每条握手前全额保留 0.05 美元，失败和提前结束也占用名额。授权不随代码副本转移。

[实验入口](pilot_natural.py)校验语义判停、模型、输入输出格式和输出上限，不主动提交或创建回复。每 20 ms 输入一帧，等待判停和插话时填入静音。收到新的语音开始事件时停止播放，按回调估算的已播采样数截断。即使先收到取消也保留必要的截断信息。第二个不同回复出现就断开。未确认插话时有音频排队的样本不算有效打断。首声提前、误停和普通回复取消均单列，见[实测报告](../../docs/mobile/evidence/C04j-natural.md)。
