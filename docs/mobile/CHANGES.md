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

- **C06a · Android BYOK 安全存储**　设置页支持千问和 BosonAI 的临时使用、Keystore 加密保存、载入、替换和删除。密钥不入 SQLite、不写日志、不接真实网络。`flutter analyze` 无问题，Flutter 22 项测试通过，Android 调试包 v2 签名检查通过。真机 Keystore、供应商鉴权和 HTTPS/WSS 尚未验证。[验收记录](evidence/C06a-credentials.md)

- **C06b · 固定 WSS 目标策略**　新增千问北京业务空间和 BosonAI 官方实时地址的白名单构造与校验，拒绝任意主机、端口、路径、片段和模型参数。新增 4 项 endpoint policy 测试，Flutter 共 26 项通过。未连接真实网络。[验收记录](evidence/C06a-credentials.md)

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
