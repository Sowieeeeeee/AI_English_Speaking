# C04b · 英语小样 v1

G1-01，2026-12-14，起点 `dddebf3`。只用 Windows 本地语音合成，无音频文件、麦克风、真实会话和供应商请求。模型费用为零。

- [样本和生成方法](../../../experiments/realtime/pilot_samples.py)固定 15 个虚构英语片段，组成 10 例。PowerShell 7.7.0 调用 Microsoft Zira Desktop，语速 0、音量 85，16 kHz 单声道 PCM16 小端。音频通过管道在进程内传递。Windows PowerShell 5.1 的脚本执行不可用，改用本机 PowerShell 7，未改系统策略。
- [冻结清单](../../../experiments/realtime/pilot-v1.json)记录每例序号、类型、总输入时长、有效语音结束点、停顿和插话标记、两部分各自的 SHA-256。输入共 42.80 秒，最长 4.86 秒。重复合成的 10 组哈希全部一致。正式发包前重新生成并检查，差异会中止。
- 使用 20 ms 帧，按 Web 的 0.016 音量阈值裁去片段首尾低能量帧，首尾补 120 和 800 ms 静音。句尾取最后一个有声帧结束处，分辨率为 20 ms。样本 6、7 的句间空隙在第一个片段后分别插入 400 和 900 ms。样本 8–10 的后半段单独保留，计划从播放器启动后 300、750、300 ms 开始注入。
- 初版自我介绍含一个意外的长停顿，改为单句后重新冻结。按 300 ms 最低语音和 700 ms 静音模拟首次提交，除第 7 例外均在标注句尾后 700 ms 提交。第 7 例于 1000 ms 开始停顿，1700 ms 即提交，整句到 3660 ms 结束。提前提交 1960 ms，尚未观察到模型出声，不能按抢话或首声计入。
- 检查通过 73 项实时相关测试、162 项全量 Python 测试。仍有原有一条测试客户端弃用提示。以下命令只生成标记、核对哈希和模拟判停，不用真实凭证。

```powershell
.\.venv\Scripts\python.exe -c "from experiments.realtime.pilot_samples import verified_samples, baseline_commit_ms; print([(s.number, s.end_ms, baseline_commit_ms(s)) for s in verified_samples()])"
```
