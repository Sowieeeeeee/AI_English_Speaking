# C01 · Web 测量和离线统计

2026-12-14，G0-01，分支 `codex/mobile-speaking-coach`。起点和回退位置 `85e2b54`。见[复现说明与命令](../../../experiments/realtime/README.md)。

- Windows，Python 3.12.10，Node.js 24.21.0。`pytest -q tests -k realtime` 通过 25 项，全套 114 项通过。仍有 C00 的一条测试客户端弃用警告。
- `node --test tests/realtime-benchmark.test.cjs` 通过 4 项，`node --check frontend/js/app.js` 通过。虚拟录音帧在 699 ms 静音时未触发，700 ms 时提交，开关两种状态一致。FastAPI TestClient 在普通连接和显式关闭时均未返回阶段耗时，显式开启时返回三段数值。
- 10 条离线样本导出再重算，7 条用于首声，2 条用于停播，1 条用于附和。100 条模拟任务限 8 个单位时只产生 8 条记录。覆盖重复编号、混合来源、缺失、取消、晚到、预算和意外字段。`git diff --check` 通过。
- 未测试真人、浏览器设备、真实供应商或声学出声。真实请求 0 次，模型费用 0，无可用付费额度。下一步为 C02 协议验证。
