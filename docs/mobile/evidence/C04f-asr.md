# C04f · 北京语音识别验证通过

2026-12-14 17:58 北京时间。起点 `e246d26`，范围 [G1-01-ASR](../G1-PILOT.md) 和 [G5-01](../TRACKER.md#approvals)。只调用一次 `qwen3-asr-flash`。返回 HTTP 200，`mock=false`。从本地识别请求开始到取得结果共 4,469 ms，返回英文与[第 2 条合成语音的原文](../../../experiments/realtime/pilot_samples.py)逐词相同。比较时忽略大小写和标点。

## 配置问题和修复

- API Key 页面显示的业务空间[兼容地址](https://help.aliyun.com/zh/model-studio/qwen-asr-api-reference)曾误填到实验密钥栏，密钥列表的数字 ID 曾误填到工作空间栏。原检查只判断密钥是否存在，遗漏了格式错误。已将完整地址用于 `ASR_BASE_URL`，域名首段用于 `G1_DASHSCOPE_WORKSPACE_ID`。经明确授权，实验密钥在本机显式引用应用的测试密钥。默认仍不自动共用。
- Web 端过去只识别含 `dashscope` 的地址。自动模式可能误走 Whisper，指定 Qwen 时可能退回通用域名。现在支持[业务空间专属域名](https://help.aliyun.com/zh/model-studio/regions)，错误配置在请求前停止。Web 与实验端共用请求体构造与转写解析。
- [首次返回 400](C04d-first-attempt.md)没有保留业务错误码，[第二次超时](C04e-first-retry.md)没有取得 HTTP 状态。两次均存在凭证配置问题。无法从现有证据确定各自的服务端原因。

## 验证范围

实际调用前校验了[冻结样本哈希](../../../experiments/realtime/pilot-v1.json)、两端的目标地址、凭证是否一致、模型和非模拟模式。第 2 条音频为本机合成的点餐句，16 kHz 单声道 WAV，68,800 个采样，共 4.30 秒。通过 [PilotModels.transcribe](../../../experiments/realtime/pilot_a.py) 单独识别。请求最多等待 29 秒，实际在原 10 秒内完成。返回模型与请求相符。响应报告音频 4 秒、输入 110 Token、输出 20 Token。音频文件时长与服务端报告的整数秒分开记录。

本机临时启动 Uvicorn，首页和 `/api/health` 均返回 HTTP 200。状态为 `ok`，`mock_mode=false`，已加载 Qwen 识别配置，检查后关闭临时进程。该检查只验证本地服务。独立识别成功一次，未执行真实浏览器录音、整轮对话、语音合成或长期稳定性测试。4,469 ms 不能用于评估整轮首声。B 和 C 无请求。

## 费用及后续

账本保留 `G1-01`、`G1-01-R1`、`G1-01-ASR` 三条记录，各预留 0.10 元。A 已用 3/10 个名额，0.30 元为本机预留，真实费用以[实际账单](https://help.aliyun.com/zh/model-studio/bill-query-and-cost-management)为准。按授权编号逐笔核对。样本 1 和 2 不再发送。

[ASR 与实验测试](../../../tests/test_asr.py)及[账本和协议测试](../../../tests/test_realtime_pilot.py)共 39 项通过。全量 Python 201 项、前端 4 项通过。`pip check` 通过，原有测试客户端弃用警告仍在。未存入凭证、原始响应、用户数据和音频。
