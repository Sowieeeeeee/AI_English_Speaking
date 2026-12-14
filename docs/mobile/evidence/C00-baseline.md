# C00 · Web 对照基线

2026-12-14，G0-01。由 `重构web应用` 的 `de41276a7bcbcf65ab259086e1a69bdf80c6dab8` 建立 `codex/mobile-speaking-coach`。开工时仅有 README 的计划入口和三份待归档文档，无其他暂存或工作区改动。当前提交包含这些文件及本记录。

## 重现环境

Windows x64，Python 3.12.10。本次在仓库根目录创建独立 `.venv`，从 `requirements.txt` 安装。以下为实际解析的主要依赖，供复核使用，不改变项目版本约束。

```text
fastapi==0.168.0
starlette==1.10.0
uvicorn==0.56.0
python-dotenv==1.2.4
pydantic==2.14.4
pydantic-settings==2.16.4
httpx==0.29.0
python-multipart==0.0.34
pypdf==7.3.1
pymupdf==2.2
dashscope==2.1.6
pytest==9.2.0
websockets==17.4
```

Node 24.21.0。Flutter 缓存标识为 3.41.9，Dart 3.11.5。可见 Android SDK 30、33、34、35、36、36.1、37.2 平台目录和 ADB 37.0.1。只检查版本与目录，未连接设备、编译 App、配置 macOS、Xcode 或签名。

## D0 结果

使用虚拟环境的 Python。在无本地 `.env` 的工作区核实 [测试隔离](../../../tests/conftest.py)，所有测试使用临时会话目录，模型密钥置空，涉及配置密钥的测试使用模拟实现。

- `python -m pip check` 通过。
- `python -m pytest -q tests/test_realtime.py tests/test_session_persistence.py tests/test_scoring.py` 通过 14 项。
- `python -m pytest -q` 通过 93 项，失败与跳过均为 0。Starlette 提示测试客户端使用 httpx 的弃用警告 1 条。基线保留该提示。
- `git diff --check` 通过。Windows 的 Git 换行提示不影响检查。

未调用真实模型，未使用麦克风或个人资料，无费用。下一步见 [C01](../PLAN.md#c01)。
