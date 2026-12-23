# 手机英语陪练改动记录

[开发方案](PLAN.md) · [进度与授权](TRACKER.md) · [G1 小样](G1-PILOT.md)

每次提交同步更新本文件。记录任务号、改动、检查结果和未覆盖项。用 `git log -1 --oneline --fixed-strings --grep='[任务号]'` 查实际提交。以远端同名分支的 SHA 核对同步状态。

## 2026-12-15

- **C09a · 本机 SQLite**　保存题本快照和已提交的回答，重启后续练。检查并发写入、删除、升级与失败回滚。移动端 15 项测试和 Android 调试构建通过。[验收记录](evidence/C09a-storage.md)

- **C05 · 手机练习原型**　新建 Flutter 工程，支持四个场景、看题与听题、系统朗读、模拟回答、回看及暂停后继续。静态检查、10 项组件测试、Android 离线调试构建和签名检查通过。未接真实模型和麦克风。[验收记录](evidence/C05-mobile.md)

- **C04l · 千问全模态实测与起播等待**　新增北京普通版英文转写、流式追问与本地语音合成对照，实时版起播等待设上限。千问 9 次完成，BosonAI 一次超时后暂停。保留断流观测并检查前次用量，新增 18 组变速长短句离线对照。Python 281 项、前端 4 项和依赖检查通过。未修改正式应用或完成手机验收。[报告](evidence/C04l-omni.md) · [实测记录](evidence/C04l-omni.json) · [离线记录](evidence/C04l-endpoints.json)

## 2026-12-16

- **C07a · Android 本地录音和临时回听**　新增原生 `AudioRecord`/`AudioTrack` 桥接和练习页按住说话控件。录音仅在内存中保留，最多 60 秒，权限拒绝、取消、后台和迟到回调均有处理。`flutter analyze` 无问题，Flutter 19 项测试通过，Android 调试包 v2 签名检查通过。未做真机声学、蓝牙、iOS 或真实模型测试。[验收记录](evidence/C07a-audio.md)
- **C07a 稳定性修复**　补上长按松手早于权限或录音启动回调时的手势取消，避免迟到启动造成后台录音。同步更新 C07a 证据。

- **C07a 回听修复**　回听等待 `AudioTrack` 播放头完成后再发送完成事件，避免尾音被立即 `stop()` 截断。

- **C06a · Android BYOK 安全存储**　设置页支持千问和 BosonAI 的临时使用、Keystore 加密保存、状态检查、替换和删除。页面不读回明文 Key，密钥不入 SQLite、不写日志、不接真实网络。`flutter analyze` 无问题，Flutter 21 项测试通过，Android 调试包 v2 签名检查通过。真机 Keystore、供应商鉴权和 HTTPS/WSS 尚未验证。[验收记录](evidence/C06a-credentials.md)
- **C06a 安全收紧**　安全存储异常不再静默显示为“没有保存密钥”，设置页会提示重新输入或检查设备安全存储。

- **C06b · 固定 WSS 目标策略**　新增千问北京业务空间和 BosonAI 官方实时地址的白名单构造与校验，拒绝任意主机、端口、路径、片段和模型参数。新增 4 项 endpoint policy 测试，Flutter 共 26 项通过。未连接真实网络。[验收记录](evidence/C06a-credentials.md)

- **C08a · 实时连接契约层**　新增供应商无关的实时会话客户端，固定连接代次、事件去重、迟到事件丢弃、有界音频队列和插话清理。新增 4 项假传输测试，Flutter 共 30 项通过。未接真实模型或网络。[验收记录](evidence/C08a-contract.md)

- **C08a 稳定性修复**　关闭或失败的实时客户端拒绝迟到事件，避免旧音频重新填充队列。回归测试同步覆盖。

- **C09b · SQLite 实时话轮记录**　数据库迁移到版本 4，新增连接代次、事件 ID、事件去重、转写、AI 文字和已确认播放进度的本地话轮表。重复、旧连接、已完成和已删除会话的迟到写入均拒绝。Flutter 32 项测试通过，尚未接入真实模型事件。[验收记录](evidence/C09b-turns.md)

- **C09b 稳定性修复**　数据库迁移到版本 4，新增实时事件去重表，补上同一话轮中较早重复事件的拒绝逻辑。

- **C09c · 供应商无关实时话轮协调器**　把实时客户端、PCM 分块、SQLite 话轮状态和事件落库串成一条本地流程。所有话轮写入经过串行队列，新增异步写入屏障、取消后递增话轮序号、错误落库和关闭清理；传输失败不自动重试。`flutter analyze --no-pub` 无问题，Flutter 全套测试 36 项通过。未接真实模型或真机。[验收记录](evidence/C09c-coordinator.md)
- **C10a · 供应商无关双模式练习控制层**　新增录音、提交、事件、回复音频、播放进度和取消状态机。终态话轮仍能保存实际播放毫秒数，新增 2 项控制层测试。`flutter analyze --no-pub` 无问题，Flutter 全套测试 38 项通过。未重复构建 Android，Windows 无法构建 iOS，未接真实模型或真机。[验收记录](evidence/C10a-controller.md)
- **构建策略调整**　普通代码提交只执行静态检查和 Flutter 测试。Android APK 与 iOS 构建改为按需单独执行，避免每次提交重复编译。
- **C10b · FastAPI 后端网关与联网模式**　新增 `COACH_BACKEND_URL` 构建参数、会话创建、WSS 实时传输、联网练习入口和事件映射。后端继续读取 `.env` 中的供应商配置，手机端不读取 `.env` 或携带供应商 API Key。`flutter analyze --no-pub` 无问题，Flutter 全套测试 42 项通过。未调用真实 API，未重新构建 Android 或 iOS。[验收记录](evidence/C10b-backend-gateway.md)
- **C10c · 联网回复播放与会话收尾**　回复音频自动进入平台播放桥，播放完成后保存 PCM16 对应的已播放毫秒数，联网练习结束调用 FastAPI 会话收尾接口。`flutter analyze --no-pub` 无问题，Flutter 全套测试 42 项通过。未重新构建 Android 或 iOS，未做真机和真实 API 验证。[验收记录](evidence/C10c-playback.md)
- **C10d · 实时连接生命周期与断线处理**　WebSocket 异常和远端关闭进入失败状态，主动关闭释放旧连接，失败连接拒绝继续提交，新增断线回归测试。`flutter analyze --no-pub` 无问题，Flutter 全套测试 43 项通过。未重新构建 Android 或 iOS，未做真实网络和真机验证。[验收记录](evidence/C10d-connection-lifecycle.md)
- **C10e · 移动实时回复固定 PCM16**　实时 WebSocket 新增 `audio_format` 协商。Web 端省略参数时继续收到 MP3，手机网关固定请求 16 kHz、单声道、16-bit 原始 PCM，并把协议格式回显在 `ready` 事件。新增 Python 与 Flutter 回归测试。目标 Python 回归 15 项、Flutter 全套测试 44 项、静态分析通过。未做真实供应商、真机声学或 APK 构建验证。[验收记录](evidence/C10e-pcm16.md)
- **C10f · C10 双模式闭环收口**　连续模式接入 Android `AudioRecord` PCM 帧流和本地 900 ms 静音判停，插话会先停止旧回复并重新开始话轮。联网会话的开场、恢复开场统一请求 PCM16，断开后可恢复同一服务端会话并继续多轮，结束和删除路径保持不变。真实百炼联调完成 ASR、LLM、PCM16 TTS、两轮恢复和会话收尾。Python 全量 299 项、Flutter 全量 46 项、`flutter analyze --no-pub`、`pip check` 和 Android debug APK 构建通过。未做真机声学、iOS 或正式签名验收。[验收记录](evidence/C10f-closure.md)
- **C10g · Android 局域网联调包**　正式 manifest 补上 INTERNET 权限，debug 变体仅为同一局域网真机联调临时允许 HTTP，正式构建仍要求 HTTPS/WSS。真实 FastAPI 健康检查从本机和局域网地址均通过，合成英语真实链路返回非空转写、回复和 PCM16 音频。生成带 `COACH_BACKEND_URL=http://10.144.52.160:8000` 的 Android debug APK，SHA-256 为 `2FBEACEB1349EB2F91E7517405E9BB6FA0AACC94B6231096D36552122065EB3F`。未检测到真机，声学和网络切换仍待 C14。[验收记录](evidence/C10g-lan-debug.md)
- **C11 · 资料驱动追问**　新增材料预览接口和手机选段流程。TXT/MD 本地预览，PDF 通过预览接口提取，只有用户确认的选段进入联网会话。选段摘要、页数和来源写入本机 SQLite，不保存原始文件或密钥。Python 资料/会话回归 32 项，Flutter 窄回归 13 项，静态分析通过。[验收记录](evidence/C11-material-grounding.md)
- **C12 · 有证据的复盘**　结束后异步读取复盘结果，失败、无模型或无可靠转写显示未评估，不再以随机分数冒充失败。新增显式重新评估接口，页面区分真实和模拟结果。[验收记录](evidence/C12-review.md)
- **C13 · 薄弱项与下次重练**　用户确认建议后创建带来源会话、目标和改写内容的短练习，重启可恢复，删除来源时级联清理重练。忽略建议不会创建练习。[验收记录](evidence/C13-repeat-practice.md)
- **C14 · Android 内测验收准备**　新增 `scripts/mobile-c14-android.ps1`，自动核对 APK 摘要、包名、权限、ADB 设备数量和后端健康状态，并记录真机执行命令。当前没有连接 Android 真机，未把 C14 标记为通过。[准备记录](evidence/C14-android-readiness.md)
- **C15 · iOS 适配准备**　Flutter iOS 入口启用，新增 AVAudioEngine PCM16 录音/播放桥、麦克风权限说明和 Keychain 凭证存储，并增加源文件就绪检查脚本。当前 Windows 环境没有 Xcode 或 iPhone，未把 iOS 编译、签名和真机验收标为通过。[准备记录](evidence/C15-ios-readiness.md)
- **C16 · 发布候选复核**　新增发布候选审计脚本和隐私、权限、安装恢复、版本兼容与已知阻塞材料。Android 候选版只等待 C14，iOS 因无 macOS/Xcode 无限期搁置。[复核记录](evidence/C16-release-candidate.md)
- **C16a · 实时模型可切换与 HTTPS 构建入口**　FastAPI 网关新增 `pipeline` 与 Qwen Audio Realtime 供应商选择，支持 `qwen-audio-3.1-realtime-flash` 等白名单型号，手机端通过模型列表选择本次会话。Qwen 上游 24 kHz PCM16 在网关重采样为现有手机协议的 16 kHz PCM16，长期 Key 仍只留在后端。新增 HTTPS-only C14 构建脚本和配置级回归测试。Python 全量回归 306 项、Flutter 全量测试 50 项、`flutter analyze --no-pub` 通过。真实 Qwen WebSocket、真机声学和正式发布仍未验收。[模型决策](evidence/C16-realtime-model-selection.md)
- **C16b · Qwen Audio Realtime 真实网关冒烟**　使用本机合成英语通过 FastAPI 网关完成 1 次真实 `qwen-audio-3.1-realtime-flash` 单轮请求，收到转写、分帧音频、回复文字和 `turn_complete`，约 3,164 ms。未核对账单，未宣称手机首声、声学质量或多轮稳定性。[真实冒烟记录](evidence/C16-20261222-qwen-realtime-smoke.md)
- **C17 · 跨会话学习者长期记忆设计**　归档知识点表、评分建议闸门、手机 SQLite v7、画像和会话注入的设计与执行计划。首版不新增模型调用，不保存原始录音或服务端画像。[设计记录](evidence/C17-learner-memory-design.md)
- **C17a · 固定学习者知识点表**　新增 9 个固定知识点及未知值回退规则，作为评分、画像和会话注入的单一 ID 来源。新增 3 项后端测试通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17b · 评分建议字面闸门**　评分提示词要求回显真实用户话轮和原句片段。服务端只保留指向真实用户话轮且逐字命中的建议，未知知识点归为“其他”，模拟评分不生成建议。定向评分回归 14 项通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17c · 复盘建议字段透传**　summary API 透传知识点、标签、错句和改写字段，并为历史评分结果提供空字符串默认值。新增 2 项接口回归，连同评分测试共 9 项通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17d · 会话开始净化 learner focus**　会话入口接收学员确认的错误点，折叠空白、限制长度、去重并最多保留 3 条，旧会话兼容空列表。新增 3 项定向测试，连同会话回归共 23 项通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17e · 把 learner focus 注入陪练提示词**　Turn、pipeline 实时和 Qwen Audio Realtime 均接收已净化的 learner focus，提示词明确将引用文本视为数据并禁止提及清单。新增提示词和话轮转发回归，17 项通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17f · SQLite v7 学习者证据与画像**　手机端新增 `learner_evidence` 和 `learner_point_state` 表，支持去重、撤回、已掌握状态、画像聚合、focus 生成和会话删除级联。v6 数据库升级、证据读写和既有存储回归共 11 项通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17g · 手机网关接收建议并发送 focus**　网关解析 summary 的知识点建议，能通过服务端 transcript 找到对应用户原句，并在会话开始时只发送非空 learner focus，不携带 API Key。Flutter 网关回归 12 项通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17h · 复盘确认学习者建议**　复盘页只展示通过字面闸门的建议，学员点击“记住这个点”后写入本机证据表，可选择同时加入现有重练流程。静态分析和 Flutter 全量测试通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17i · 学习档案与会话注入接线**　手机新增学习档案页，支持撤回证据、标记已掌握和重新关注。创建联网会话前读取画像并发送最多 3 条未掌握 focus。静态分析和 Flutter 全量测试通过。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C17j · 跨会话学习者记忆全量回归**　Python 全量回归 325 项，Flutter 全量测试 59 项，`flutter analyze --no-pub` 无问题，Node 实时回归 4 项通过。C17 代码链路已完成，Android/iOS 真机行为仍需独立验收。[C17 设计记录](evidence/C17-learner-memory-design.md)
- **C18a · 学习者记忆边界加固**　修复评分结果乱序时建议绑定错误话轮的问题，保留合法的模型 `turn_index` 并为旧输出保留位置回退。清空空历史时同步清理全局已掌握状态。新增回归后，评分定向测试 15 项、记忆测试 6 项通过。[C18 加固记录](evidence/C18-learner-memory-hardening.md)
- **C18b · C18 全量回归**　Python 全量回归 326 项，Flutter 全量测试 60 项，`flutter analyze --no-pub` 无问题，Node 实时回归 4 项通过。[C18 加固记录](evidence/C18-learner-memory-hardening.md)
- **C19a · 听题模式隐藏题目回归**　补充开始练习和重新打开未完成会话时默认隐藏题目的 Widget 测试，只有点击“查看题目”才显示。`practice_test.dart` 12 项和静态分析通过。会话题库扩展等待真机听题测试完成后再做。[C19 记录](evidence/C19-listening-mode.md)
- **C19b · Android 真机听题与联网多轮验收**　在 Android 16 真机完成听题隐藏/查看、麦克风录音、回听、三题本地收尾、历史删除和后台恢复。局域网 HTTP debug 真实联网三轮均收到 ASR `Thank you.`、AI 回复和复盘建议。设备缺少英语系统语音包，外放/耳机/蓝牙/系统中断与正式 HTTPS/WSS 仍未验收。[真机记录](evidence/C19-20261223-android.md)
- **C19c · 修复联网开场音频期间无法开始录音**　实时控制器在启动新话轮前先停止仍在播放的 AI 音频，避免 Android 音频桥接因 `playing=true` 返回失败。新增回归测试，Flutter 全量 61 项和静态分析通过，修复包已在 Android 16 真机验证真实录音、ASR 和 AI 回复。[修复记录](evidence/C19c-realtime-recording.md)
- **C20 · 连续对话无限轮数与自动保存**　实时会话不再在本地第 3 轮结束，连续模式每个话轮自动保存转写并继续监听，结束按钮负责最终收尾。Flutter 全量 62 项和静态分析通过，新 APK 已构建但真机在安装前断开，第 4 轮硬件验证待补。[实现记录](evidence/C20-continuous-dialogue.md)
- **C14a · HTTP debug 真机回归与模型下拉修复**　在 Android 真机上启动应用并安装 HTTP debug APK，发现模型选择下拉框长文本溢出，改为展开布局和单行省略。修复后 Flutter 50 项测试、静态分析和离线 APK 构建通过，修复包 SHA-256 为 `221E8E7DABCB094C293D03EA702F3E88F51B28ED55377CA2F853A51287CCCEC2`。设备再次断开，声学和系统中断用例仍未完成。[真机记录](evidence/C14-20261222-android-http-debug.md)

## 2026-12-14

- **C00 · `85e2b54`**　归档开发方案、进度和验收规则。原版测试 93 项通过。[基线记录](evidence/C00-baseline.md)
- **C01 · `bcb63b1`**　Web 分段计时默认关闭。支持脱敏统计、离线回放和预算停止测试。Python 114 项、前端 4 项通过。[测量记录](evidence/C01-baseline.md)
- **C02 · `55edf65`**　Higgs 离线事件适配，按已播采样截断和丢弃旧回复。Python 133 项通过。[准入核对](evidence/C02-higgs.md)
- **C03 · `8a8be16`**　千问离线握手、拒绝和部分播放处理。Python 160 项、前端 4 项通过。以上四次提交已核对远端分支，尚无真实模型数据。[准入核对](evidence/C03-qwen.md)
- **C04a · 授权和同步**　登记 G1-01 小样范围与 G5-01 推送范围。在本工作副本安装[同步脚本](../../scripts/mobile-post-commit)。仅限指定仓库和手机分支，普通推送后核对远端哈希。检查文档引用、Shell 语法与分支保护。没有进行模型调用。

- **C04b · 英语小样**　离线合成 10 个试次，冻结哈希与时间标记。修正普通样本的意外停顿，复现 900 ms 停顿被提前提交。Python 162 项通过，未调用模型。[样本证据](evidence/C04b-samples.md)

- **C04c · G1 准入和首例**　加入独立实验入口、分币种预留账本及 A 首例计费流程。抽出 FastAPI 会话依赖以隔离原 Web 数据。真实入口按条件停在外发前，Python 171 项和前端 4 项通过。[执行记录](evidence/C04c-preflight.md)

- **C04d · 首例失败与计费核对**　完成 A 第 1 例真实识别请求，HTTP 400，未重发。加入分阶段脱敏诊断、待结算预检和按编号运行普通样本的能力。Python 179 项、前端 4 项通过。[首例执行记录](evidence/C04d-first-attempt.md)

- **C04e · 首例重试与 BosonAI 配置**　A 按补充授权重试一次，识别阶段超时。两笔预留分开结算，合并检查预算和次数。B 可直接读取 `BosonAI_API_KEY`，未联网。Python 183 项、前端 4 项通过。[重试记录](evidence/C04e-first-retry.md)

- **C04f · 修复北京 ASR 配置并验证识别**　支持工作空间专属域名，拦截错填的密钥和数字 ID。修正后真实识别返回 HTTP 200，4,469 ms，逐词匹配。Python 201 项、前端 4 项通过。[单项识别记录](evidence/C04f-asr.md)

- **C04g · 记录超时位置并提前加载证书**　按 A 全额预留继续，串行执行第 3–6 条。Web 复用证书校验配置，隔离实验另外复用同一轮的 HTTP 连接。三次识别和对话 HTTP 200，四例整轮超时。Python 208 项和前端 4 项通过。[分段耗时与限制](evidence/C04g-latency.md)

- **C04h · 验证长停顿和插话**　增加局部续说、播放中插话观测、合成有声窗计时和次数耗尽提示。第 7 条提前提交后取消，第 8 条完整播放但未停播，第 9 条合成超时。Python 214 项、前端 4 项通过。[结果和待补测项](evidence/C04h-pilot.md) · [脱敏试次](evidence/C04h-trials.json)

- **C04i · BosonAI 与千问真实手动单轮**　增加单次提交、回传配置与用量校验、流式音频输出和独立预留。B 占用 10 个名额，9 次有声回复，首次配置检查未通过。C 同句 1 次返回语音。Python 229 项、前端 4 项通过。[实测报告](evidence/C04i-manual.md) · [逐次记录](evidence/C04i-manual.json)

- **C04j · BosonAI 自动对话六条实测**　加入独立预留、语义判停、播放游标和插话计时。处理先取消后通知的事件顺序，防止首轮生成完成时切掉后半句。两次句内停顿都抢话，主动插话一次确认停播、一次待确认，短附和误停。Python 245 项、前端 4 项通过。未测真机和正式组。[小样结论与限制](evidence/C04j-natural.md) · [逐条记录](evidence/C04j-natural.json)

- **C04k · 可重复实验和本地判停**　G1-03 允许同一样本重复执行，旧批次记录不变。新增本地判停、降低音量、暂停与按播放进度恢复。BosonAI 12 次、千问 1 次均收到音频。两次可恢复暂停约 50–54 ms，附和也会暂停约 1 秒。Python 264 项、前端 4 项和依赖检查通过。未改正式应用。[实测报告](evidence/C04k-local.md) · [逐次记录](evidence/C04k-local.json)
