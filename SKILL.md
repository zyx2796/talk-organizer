---
name: talk-organizer
description: 把一个论文或研究材料组织成"能上台"的学术汇报：先定听众、时长、页数三个数，再为每页定唯一主张并绑定材料定位，按叙事骨架排页与分配秒数，写只补充页面之外信息的讲稿备注，预判机制性与推广性追问并给出可引用依据，最后导出可编辑 PPTX 与页级证据映射。Use when a task asks for a seminar/group-meeting/defense/reviewer talk from existing material with a fixed audience, duration or slide count, page-level claims with evidence locators, speaker notes, or a Q&A pack. Do not use for paper reading, figure production, or writing a paper.
---

# 按听众与时长组织学术汇报

学术汇报不是把论文压成页。同一份研究，组会要讲方法与进度，答辩要讲创新与边界，评审要讲结论
强度；听众、时长、页数与模板一起决定**哪些内容上页、按什么顺序讲、每页留一句什么话**。

这个 skill 只做"从已有内容材料到可讲页面"这一段，并且把三件事做成可复核的：
**每页的主张能回到材料某一行**、**叙事顺序服务于指定听众与时长**、**从材料到成稿的取舍有记录**。

## 第一条命令（照这个跑，不要先读完全文）

```bash
python3 /skills/weekly-skill/main.py /input /app/output /app/work
```

三个位置参数可省略，缺省即 `/input`、`/app/output`、`/app/work`；只要求 Python 3.10+，不要求 bash。
等价入口：`sh /skills/weekly-skill/run.sh`。退出码 0 表示 `result.json` 已写出——**是否成功看
`result.json` 的 `status`，不看退出码**。

## 先定三个数，再排页

| 数 | 从哪里取 | 取不到怎么办 |
|---|---|---|
| 听众 | `case.json` 的 `audience`/`target_audience`/`听众`，或 task.md 里"面向…" | 标 `inferred`，按同行处理，写进 `LIMITS.md` |
| 目标（听完要能判断什么） | `goal`/`objective`/`目标`，或 task.md 的"目标是…" | 按听众类型给默认目标，同样标 `inferred` |
| 时长 / 页数 | `duration_minutes`/`minutes`/`时长`、`slide_count`/`max_slides`/`页数` | 时长默认 12 分钟，页数按每分钟约一页推算 |

时间账只有一个算法：`内容预算 = 时长×60 − 一次缓冲（≥8 分钟扣 60 秒，否则 30 秒）`，
`每页秒数 = 预算 ÷ 页数`。12 分钟 12 页是**每页 55 秒**，不是 60 秒。低于 20 秒的页要合并，
高于 150 秒的页要拆——这两条由检查项强制，不靠自觉。

## 输入

执行契约给 `/input/case.json` 与 `/input/task.md`，其余材料按题目提供：

| 输入 | 期望内容 | 缺了会怎样 |
|---|---|---|
| 论文/材料 | `.pdf` / `.md` / `.txt` / `.docx` / `.tex`，可带 `.csv` 与图片 | 只有缺口说明页，`status=partial` |
| `case.json` | `case_id`、`output_contract`，可选听众/时长/页数/语言/模板 | 约束回落到 task.md，再回落到默认值 |
| 模板 `.pptx` | 组织方母版（画布/主题字体/配色） | 用自带 16:9 版式，并在 `LIMITS.md` 写明未采用 |
| 图片/图注 | `fig1.png`、`Figure 1. …` 或 PDF 内嵌图 | 只挂图号引用，不伪造图形 |

**先读文件，不靠标签猜内容。** 页面上每个数字都必须能在材料里逐字找到；材料里没有的数字不许出现。

## 输出（`/app/output`）

| 文件 | 内容 | 谁用 |
|---|---|---|
| `talk.pptx` | 可编辑演示：每页一个主张、讲者备注、页码、页脚、图与图注 | 主结果 |
| `BRIEF.md` | 听众/目标/时长/页数及其**来源**、时间账、模板事实 | 复核"为谁而讲" |
| `LEDGER.json` `.md` | 每条主张：原文摘句、文件与行/页、图号、数字、证据强度、边界 | 页级金标准 |
| `STORYBOARD.md` / `SLIDE_PLAN.json` | 逐页角色、行动式标题、秒数、主张 id、图 | 复核叙事与取舍 |
| `TIMELINE.md` | 起止时间表，合计必须等于预算 | 排练与控时 |
| `SPEAKER_NOTES.md` | 逐页讲稿：口头补充、过渡、预判追问 | 上台 |
| `QA.json` `.md` | 5–8 条问答，含机制性/推广性追问，答案只用台账行拼成 | 答问 |
| `EVIDENCE_MAP.json` `.md` | **从成品逐页回查**材料：定位 + 逐字/改写/未匹配三态 | 查"这句话哪来的" |
| `EDITORIAL_CHECK.json` `.md` | 18 项编辑检查（页数、时间、标题、覆盖、问答…） | 自证 |
| `CHECKS.json` | 文件级自检（包结构、文本可编辑、数字溯源、溢出） | 自证 |
| `VERSIONS.json` `CHANGES.md` | 版本与取舍记录 | 迭代可回退 |
| `LIMITS.md` `REPORT.md` | 限制、未完成项、本次做了什么 | 一页读懂 |
| `result.json` | `case_id`、`status`、契约字段、证据、不确定、改动记录 | 契约 |

## 硬规则（照这几条，不要临场发挥）

1. **一页一个主张，标题就是主张。** `Methods`/`Results`/`背景`/`结论` 这类章节名做标题会被
   `action_titles` 判负；标题里要有动词或数字。
2. **数字只搬运，不重算。** `2.4 fold` 就写 `2.4 fold`；页面上找不到出处的数字由
   `numbers_traceable` 报错。
3. **要点是原文的连续引用，不是改写。** 这样 `EVIDENCE_MAP` 能给出"逐字命中"，读者能 ctrl-F 找到。
4. **限制页不可省。** 材料没写局限时，只列可核查的边界（n、单一条件、时长），并标明
   "材料未报告局限"，不编造。
5. **页数不够时先拆有两条主张的页，再从台账里未被使用的主张单独成页**；都没有才用
   "来源与核查页""问答备用页"，绝不重复已有主张或灌通用背景。
6. **问答只用台账**：能确定什么 → 依据在哪 → 不覆盖什么。答不出来就写"材料未支持"。
7. **模板只采纳能采纳的**：画布、主题字体、主题配色读出来就用；母版由 `pptlib/tmpl.py` 重建，
   不做别人母版的字节级搬运，也不声称做了。
8. **渲染是渲染，示意图不是导出。** 没有 LibreOffice 时 `preview.mode=unavailable`，
   **不写 PNG 冒充导出**，`status` 降为 `partial`。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料为空/不可解析 | 只交付标题页 + 缺口说明页，`status=partial`，`LIMITS.md` 列出需要补什么 |
| 没有 `case.json` | 约束从 `task.md` 解析（"10 分钟""最多 9 页""组会"），来源记为 `task.md` |
| 模板打不开/加密 | 记录 `template_not_adopted`，改用自带版式，检查项 `template_constraint_recorded` 报 error |
| PDF 无文字层 | 文本抽取回落（pypdf → pdftotext → 内置流解析），抽取方式写进 `source_extractors` |
| PDF 图裁不出来 | 保留图号引用与图注，`pdf_figures.notes` 说明原因 |
| 字体缺失 | 只声明常见字体（Arial / Microsoft YaHei / Noto Sans CJK），渲染器替换由 `LIMITS.md` 提示 |
| 页数装不下 | 先删证据最弱的结果页（保护标题/问题/方法/限制/结论），逐条写进 `CHANGES.md` |
| 页数填不满 | 拆页 → 台账补页 → 来源页 → 问答备用页；仍不足则如实短页并记 `slide_count_short` |
| 运行失败 | `result.json` 写 `status=failed` + 失败原因 + 诊断尾部，`LIMITS.md` 同步 |

## 文件地图

```
main.py                       入口（无 shell 依赖）
run.sh                        同一件事的 POSIX sh 版
resources/brief.py            听众/目标/时长/页数与时间账
resources/ledger.py           台账：定位、原句、数字、强度、边界、去重
resources/narrative.py        叙事骨架、行动式标题、逐页秒数、备注、补页
resources/qa.py               问答包（含机制性/推广性追问）
resources/editorial.py        18 项编辑检查
resources/talk_build.py       出 deck、采纳模板、真实渲染
resources/talk_docs.py        BRIEF/LEDGER/STORYBOARD/TIMELINE/QA/证据/检查/限制
resources/talk_result.py      result.json（契约字段 + 诚实状态）
resources/talk_compile.py     编排：brief → ledger → narrative → qa → deck → evidence → checks
resources/scan.py             材料读取与分块（PDF/MD/DOCX/CSV/图片）
resources/claims.py           句级角色、标题、数字
resources/figs.py             图注注册表与引用解析
resources/pdf_figs.py         从 PDF 页里裁真实图表
resources/evidence.py         逐页证据三态
resources/validate.py         文件级 16 项自检
resources/version.py          版本库与改动记录
resources/pptx_read.py        读包（模板事实、页级形状）
resources/pptlib/             纯标准库 OOXML / 度量 / PNG / PDF
resources/selftest.py         6 个合成案例的回归断言
```

## 维护

- 版式常量在 `pptlib/tmpl.py`：画布、字号阶、版心、四个 layout。改版式只改这里。
- 叙事骨架在 `narrative.PATTERNS`：`conference` / `group_meeting` / `defense` / `journal_club` /
  `review` / `teaching` / `interdisciplinary`；加一种听众只需加一条槽位表。
- 中英文线索词分别在 `claims.py` 与 `brief.py`；扩语言先扩这两处。
- 回归：`python3 resources/selftest.py`（6 案例，断言页数/时间/绑定/问答/成品可开/导出诚实性）。
