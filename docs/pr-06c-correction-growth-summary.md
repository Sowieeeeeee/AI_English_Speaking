# PR-06c: 语法纠正、中文检测、成长激励与口语化总结

## 产品目标

在 PR-06b（评分/回放/管理/自动保存）基础上，让评分系统从"给分数"升级为"帮你进步"：

1. **语法纠正** — 低分句给出修改后的正确写法
2. **中文检测** — 中英混杂自动识别并惩罚
3. **成长激励** — 等级体系 + 连续练习天数
4. **口语总结** — 训练后生成可播放的英文总结 + 场景高频词

---

## 1. 语法纠正（P0）

LLM 评分 prompt 新增 `correction` 字段：
- `grammar < 6` → 提供完整修正句
- `grammar >= 6` → `correction: ""`

前端在低分 turn 下方绿色卡片显示修正建议。

## 2. 中文检测（P0）

双重机制：
| 层 | 实现 |
|----|------|
| 后端规则 | `scoring.py` 中用正则 `[一-鿿]` 检测，标记 `has_chinese: true` |
| LLM prompt | 含中文 → grammar ≤ 3, overall ≤ 3 |
| Mock 模式 | 含中文 → grammar/overall 随机 1-3 |

前端显示 ⚠️ 警告 + 黄色左边框。

## 3. 成长激励（P0）

| 等级 | 分数 | 标签 |
|------|------|------|
| 🌱 Beginner | 1-4 | Every conversation makes you better! |
| 🌿 Growing | 5-6 | Making good progress! |
| 🌳 Confident | 7-8 | Speaking with confidence! |
| 🏆 Fluent | 9-10 | Near-native fluency! |

🔥 连续练习天数：统计最近 7 天有 ≥3 turns 的 session 天数。

## 4. 口语化总结 + 高频词汇（P0）

LLM 评分后额外输出：
- `summary_audio_text`：2-4 句口语化英文总结
- `keywords`：5-7 个该场景高频核心词

前端展示总结卡片 + 🔊 播放按钮（speechSynthesis）+ 关键词 chips。

---

## 5. 关键文件

| 文件 | 变更 |
|------|------|
| `backend/app/services/scoring.py` | 中文检测 + correction/summary/keywords 解析 |
| `backend/app/prompts/scoring.txt` | 新 prompt：correction、中文惩罚、summary、keywords |
| `backend/app/models/schemas.py` | ScoreDetail 加 correction/has_chinese；TurnScore 加 summary_audio_text/keywords |
| `backend/app/api/summary.py` | 透传新字段 |
| `backend/app/main.py` | 透传新字段 |
| `frontend/js/app.js` | 等级/streak 计算；correction 显示；中文警告；summary 播放；keywords |
| `frontend/css/style.css` | 新样式：level/chinese/correction/summary/keywords/streak |
| `docs/pr-06c-correction-growth-summary.md` | **新建** |

---

## 6. 验收标准

1. ✅ grammar < 6 → 显示绿色修正建议句
2. ✅ 含中文 → grammar ≤ 3 + ⚠️ 警告
3. ✅ 等级徽章 + 鼓励语
4. ✅ 🔥 streak 天数
5. ✅ 口语总结卡片 + 🔊 播放
6. ✅ 5-7 个场景关键词 chips
7. ✅ 83 tests pass

---

## PR 栈

```text
PR-06   多轮对话记录与质量评分
PR-06b  对话回放、记录管理与自动保存/恢复
PR-06c  语法纠正、中文检测、成长激励与口语化总结  ← 本文档
```
