# PR-01：项目脚手架与架构

## 功能描述

赛题一 MVP 底座：单进程 FastAPI 托管 API 与静态前端，场景化英语口语练习的可运行骨架。

## 架构

```text
Browser  →  http://127.0.0.1:8000
              ├── /              → frontend/ (HTML + JS + CSS)
              └── /api/*         → FastAPI routers
```

## 目录职责

| 路径 | 职责 |
|------|------|
| `backend/app/api/` | HTTP 接口（health、scenarios、session、dialogue） |
| `backend/app/core/` | 场景目录、会话存储、上传限制等 |
| `backend/app/services/` | ASR / LLM / TTS / OCR 等外部能力封装 |
| `backend/app/prompts/` | 各场景 system prompt 与材料提示 |
| `frontend/` | 录音、对话 UI、实时模式、资料预览面板 |
| `tests/` | pytest 冒烟与回归 |
| `docs/pr-*.md` | 按 PR 版本记录的设计与验收说明 |

## 演进说明

本文件描述 **PR-01** 的布局原则；数据流与能力随 PR-02～PR-05 迭代，完整路线图见根目录 [README.md](../README.md#pr-路线图)。
