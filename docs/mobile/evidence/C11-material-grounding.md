# C11 · 资料驱动追问

2026-12-21。C11 的手机入口和 FastAPI 选段契约已实现。

## 已实现

- 手机可选择 TXT、Markdown、PDF，TXT/Markdown 在内存中预览，PDF 通过 `/api/context/preview` 只做提取预览，不创建练习会话。
- 用户可编辑确认发送的选段，联网会话创建只发送 `context_text` 和文件名。未确认的原始文本不会进入会话上下文。
- 预览阶段可能展示文件中可读的完整摘录，模型调用前必须经过选段编辑。最终会话快照只保存确认文本，未选标记不会出现在会话上下文。
- FastAPI 新增 `POST /api/context/preview`，沿用 10 MiB 文件限制、文本/PDF 页码和结构提取。
- 选段材料以 `MaterialContext` 写入本机 SQLite，重启后仍能看到文件名、页数、提取方式和摘要。API Key、原始文件和音频不写入数据库。
- 联网练习页显示已确认资料摘要，后端继续按页面/段落结构选择追问上下文。

## 自动检查

- Python 资料与会话回归：32 passed
- Flutter 存储与网关回归：13 passed
- `flutter analyze --no-pub`：通过

## 边界

尚未在 Android 真机执行文件选择、PDF 权限、弱网和真实材料练习。PDF 扫描件的 OCR 处理地域与供应商留存仍按后端配置，真机结果归入 C14。
