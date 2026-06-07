# PR-05c：附件内容右侧参考面板

## 产品目标

用户选择参考资料后，在 **主页面右侧** 直接展示 **原始上传内容**，无需等待服务端解析或 OCR 预处理。

## 方案

| 文件类型 | 右侧展示方式 |
|----------|----------------|
| `.txt` / `.md` | 浏览器 `File.text()` 原文 |
| `.png` / `.jpg` / `.webp` | `<img>` + blob URL |
| `.pdf` | `<embed type="application/pdf">` + blob URL |

- **选文件即显示**，不必点击「开始练习」
- **服务端仍**在 session start 时做提取（供 LLM / 子情景），与右侧预览解耦
- 无附件或清除文件 → 面板隐藏

## 布局

```text
┌──────────────────────────────┬──────────────────────────────┐
│  Scenario / Practice         │  Reference material          │
│                              │  menu.txt · Original upload  │
│                              │  ┌────────────────────────┐  │
│                              │  │ raw file content       │  │
│                              │  └────────────────────────┘  │
└──────────────────────────────┴──────────────────────────────┘
```

窄屏（&lt; 900px）：面板堆叠在主栏下方。

## 关键文件

- `frontend/index.html` — `#context-panel` 多类型 viewport
- `frontend/css/style.css` — 双栏与图片/PDF 样式
- `frontend/js/app.js` — `showContextFilePreview()` 本地读取

## 测试

1. 选择场景 → 上传 `resume.txt` → 右侧立即显示全文
2. 上传 PNG → 显示图片
3. 上传 PDF → 浏览器内嵌预览（依赖浏览器 PDF 插件）
4. Clear → 面板消失
5. 开始练习后 LLM 仍可使用服务端 excerpt（`pytest` 不变）

## PR 栈

```text
PR-05b  自定义场景 + 可选资料上传
PR-05c  附件原始内容右侧参考面板    ← 本文档
PR-05d  生动教学 + 语音友好 + 上传容量（见 `pr-05d-vivid-teacher-spoken-replies.md`）
PR-05f  自定义引导式短回复（见 `pr-05f-custom-elicitation.md`）
PR-05e  体感速度优化（见 `pr-05e-latency-optimization.md`）
PR-05g  模板 / 历史保存（可选）
```
