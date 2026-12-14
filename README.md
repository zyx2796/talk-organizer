# talk-organizer — 学术汇报内容组织 Skill

把一个论文或研究材料组织成"能上台"的学术汇报：定听众/时长/页数 → 建证据台账 → 排叙事与秒数
→ 写讲稿与问答 → 出可编辑 PPTX → 回查页级证据。

- 入口：`python3 main.py <input> <output> <work>`（默认 `/input` `/app/output` `/app/work`）
- 依赖：Python 3.10+ 标准库；有则用 `PyMuPDF`（PDF 裁图）、`pypdf`/`pdftotext`（PDF 取文）、
  `soffice`（导出 PDF/PNG）、`pdftoppm`（PNG 预览）。**这些都不是必需**：缺了会降级并在
  `LIMITS.md` 写明。
- 回归：`python3 resources/selftest.py`（6 个合成案例）

## 它解决的具体问题

现有 Agent 把摘要与 Results 逐段搬成页面：页数与时长脱节、图表与页内结论不对应、讲稿缺失或与
页面重复、被追问时没有准备。这个 skill 把"组织"这一步拆成可检查的五个决定：

| 决定 | 落成什么文件 | 怎么被检查 |
|---|---|---|
| 这次汇报要达成什么判断 | `BRIEF.md` 的 goal（含来源） | `goal_visible_in_narrative` |
| 哪些内容上页 | `LEDGER.json` + `STORYBOARD.md` | `forward_coverage_every_claim` |
| 按什么顺序讲 | `STORYBOARD.md` 的角色序列（7 种听众骨架） | `roles_not_paper_sections` |
| 每页留一句什么话 | 行动式标题 + 一句主张 | `action_titles` / `reverse_coverage_every_page` |
| 被追问时怎么答 | `QA.md` + `qa_backup` 页 | `qa_answers_bound_to_source` / `qa_covers_hostile_questions` |

## 时间账怎么算

```
内容预算 = 时长 × 60 − 一次缓冲      （≥8 分钟扣 60 秒，否则 30 秒）
每页秒数 = 内容预算 ÷ 页数
```

12 分钟 12 页 → 每页 55 秒。`TIMELINE.md` 给出起止时刻，`timing_sums_to_budget` 要求逐页合计
等于预算（±2 秒）。

## 目录

```
main.py  run.sh  SKILL.md  README.md  SUBMISSION.md  TEST_RESULTS.md  GITHUB_URL.txt
environment/resources.yaml
examples/minimal_example.md
resources/   （brief / ledger / narrative / qa / editorial / talk_build / talk_docs /
              talk_result / talk_compile / scan / claims / figs / pdf_figs / evidence /
              validate / version / pptx_read / selftest / pptlib/）
```

## 复用与二次开发

- **换听众骨架**：`resources/narrative.py` 的 `PATTERNS`，一个骨架就是一张槽位表
  （角色 / 台账桶 / 最小页数 / 时间权重 / 是否必需）。
- **换版式**：`resources/pptlib/tmpl.py`（画布、字号阶、版心、四个 layout），deck 与校验共用同一份度量。
- **换语言**：`resources/claims.py`（角色线索词）与 `resources/brief.py`（约束解析）都含中英；
  加语言先扩这两处。
- **换检查口径**：`resources/editorial.py` 每项检查带 `id`/`level`/`detail`，新增一项不改流程。

## 已知边界（不承诺的事）

- 不做论文精读结论、不做科研绘图、不写论文；只做"已有材料 → 可讲页面"。
- 不做别人母版部件的字节级搬运：画布/字体/配色采纳，母版由本 skill 重建，且如实记录。
- 页面上不出现材料里找不到的数字；材料不足时交付缺口说明页，而不是灌背景。
- 没有渲染器时不会用示意图冒充导出（`preview.mode=unavailable`，`status=partial`）。
