# C12 · 有证据的复盘

2026-12-21。C12 的复盘读取、重试和失败边界已实现。

## 已实现

- 练习结束后先保留本地会话，再请求后端结束和复盘结果。
- 手机显示逐条反馈和改写建议。没有可靠转写、没有配置模型或模型请求失败时显示“未评估”，不填随机分。
- 后端 `TurnScore` 增加 `status` 与 `error`，真实评分解析失败不再回退为随机 mock 分数。
- 新增 `POST /api/session/{session_id}/rescore`，用户可以显式重试，不自动循环扣费。
- 复盘展示区区分真实结果和模拟结果。

## 自动检查

- Python scoring、session、dialogue、context 回归：32 passed
- Flutter 全量测试：46 passed
- `flutter analyze --no-pub`：通过

## 边界

当前开发机只验证了模拟评分和代码失败分支。真实模型评分质量、真机网络切换和语音时序仍需 C14/C15 设备证据。
