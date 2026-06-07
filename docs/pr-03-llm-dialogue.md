# PR3: 场景化 LLM 多轮对话

## 功能描述

用户录音识别后，系统根据场景（面试/点餐/会议）调用 LLM 生成 **英语回复**，显示在对应场景的独立对话框中。支持 MOCK（无 Key）与通义千问（百炼 API）。

## 实现思路

```text
用户录音 → ASR → user 消息入库
              → 读取会话 history + prompts/{scenario}.txt
              → LLM chat/completions → assistant 消息入库
              → 返回 transcript + assistant_reply
```

- `LLM_API_KEY` 为空时自动复用 `ASR_API_KEY`（同一百炼 Key）
- 历史仅传 user/assistant，最多 20 条
- 各场景 system prompt 来自 `prompts/interview.txt` 等

## 测试方式

1. 开始任一场景 → 按住说话 → 应出现用户气泡 + AI 英语回复
2. 多轮对话，AI 应追问而非复读开场白
3. `pytest` 通过
