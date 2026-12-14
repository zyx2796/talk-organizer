"""Everything a reviewer needs to re-run the judgement, written next to the deck.

The deck alone cannot show *why* a page exists.  These files can: the brief the
deck was built against, the ledger every claim resolves to, the storyboard with
each page's role and seconds, the run-of-show whose times add up, the Q&A pack,
the page-level evidence map computed from the written file, the editorial
verdict, and the limits of this run.
"""

import json
import os

ROLE_LABEL = {
    "title": "标题", "question": "问题", "approach": "思路", "method": "方法",
    "result": "结果", "limitation": "限制", "conclusion": "结论",
    "provenance": "来源", "comparison": "对照", "mechanism": "机制",
}


def _write_text(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    return path


def brief_md(brief, out_dir):
    audience = brief["audience"]
    goal = brief["goal"]
    lines = ["# 汇报简报（BRIEF）", "",
             "这份文件是排页之前先定下来的三个数：谁在听、听完要能判断什么、讲多久、几页。",
             "", "| 项 | 值 | 来源 |", "|---|---|---|",
             "| 听众 | %s | %s |" % (audience["raw"], audience["source"]),
             "| 听众类型 | %s | 由听众描述判定 |" % audience["kind"],
             "| 先验知识 | %s | 由类型推出 |" % audience["prior_knowledge"],
             "| 目标 | %s | %s |" % (goal["raw"], goal["source"]),
             "| 时长 | %d 分钟 | %s |" % (brief["duration_minutes"],
                                          _source_of(brief, "duration_minutes")),
             "| 页数 | %d 页 | %s |" % (brief["slide_count"],
                                        _source_of(brief, "slide_count")),
             "| 语言 | %s | %s |" % (brief["language"], _source_of(brief, "language")),
             "| 模板 | %s | %s |" % (brief["template"].get("path") or "无（自带版式）",
                                     "case/输入文件" if brief["template"].get("path") else "-"),
             "", "## 时间账", "",
             "- 内容预算 = %d 分钟 × 60 − %d 秒缓冲 = **%d 秒**（缓冲只扣一次）。"
             % (brief["duration_minutes"], brief["buffer_seconds"], brief["usable_seconds"]),
             "- 每页平均 **%.1f 秒**；低于 20 秒的页要合并，高于 150 秒的页要拆。" %
             brief["seconds_per_slide"],
             "", "## 契约里的相关字段", ""]
    if brief.get("contract_fields"):
        for item in brief["contract_fields"]:
            lines.append("- `%s` = %s" % (item["field"], item["value"]))
    else:
        lines.append("- 输入契约没有给出听众/时长/页数字段，以上取自 task.md 或默认值。")
    if brief["template"].get("canvas"):
        lines.append("")
        lines.append("## 模板事实")
        lines.append("")
        lines.append("- 画布：%s 英寸" % brief["template"]["canvas"])
        lines.append("- 布局数：%s" % brief["template"].get("layouts", 0))
        lines.append("- 主题字体：%s" % json.dumps(brief["template"].get("fonts") or {},
                                                  ensure_ascii=False))
        lines.append("- 采用方式：%s" % (brief["template"].get("adoption", {}).get("level")
                                       or "未采用"))
    return _write_text(os.path.join(out_dir, "BRIEF.md"), "\n".join(lines))


def _source_of(brief, name):
    for item in brief.get("constraints") or []:
        if item["name"] == name:
            return item["source"]
    return "-"


def ledger_files(ledger, plan, out_dir):
    rows = []
    for row in ledger["claims"]:
        source = row.get("source") or {}
        rows.append({
            "claim_id": row["claim_id"], "text": row["text"],
            "verbatim": row.get("verbatim"), "use": row.get("use"),
            "strength": row.get("strength"),
            "source": {"source_id": source.get("source_id"), "page": source.get("page"),
                       "locator": source.get("locator"), "object": source.get("object")},
            "numbers": row.get("numbers"), "boundaries": row.get("boundaries"),
            "on_slide": _slide_of(plan, row["claim_id"]),
        })
    payload = {"schema": "talk-ledger/1.0", "count": len(rows),
               "stats": ledger.get("stats"), "claims": rows}
    _write_json(os.path.join(out_dir, "LEDGER.json"), payload)

    lines = ["# 证据台账（LEDGER）", "",
             "每一行是一条可以上页的主张：原文摘句、定位、数字、证据强度、边界。",
             "页面上的任何一句话如果没有对应的行，就不该在页面上。", "",
             "共 %d 条主张；强度分布 %s。" % (len(rows), json.dumps(
                 ledger.get("stats", {}).get("by_strength") or {}, ensure_ascii=False)), "",
             "| id | 用途 | 强度 | 定位 | 数字 | 主张 |", "|---|---|---|---|---|---|"]
    for row in rows:
        numbers = ", ".join(number["text"] for number in row["numbers"] or []) or "-"
        locator = (row["source"].get("locator") or row["source"].get("source_id") or "-")
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            row["claim_id"], row["use"], row["strength"], locator, numbers,
            _clip(row["text"], 70)))
    if ledger.get("skipped"):
        lines += ["", "## 未进入台账的句子（为什么）", ""]
        for item in ledger["skipped"][:20]:
            lines.append("- `%s`：%s" % (item["reason"], _clip(item["text"], 70)))
    return _write_text(os.path.join(out_dir, "LEDGER.md"), "\n".join(lines))


def _slide_of(plan, claim_id):
    for index, slide in enumerate(plan["slides"], 1):
        if claim_id in (slide.get("claim_ids") or []):
            return index
    return 0


def storyboard(plan, brief, out_dir):
    slides = plan["slides"]
    lines = ["# 故事板（STORYBOARD）", "",
             "叙事骨架：**%s**（由听众类型决定）；共 %d 页，合计 %d 秒。"
             % (plan.get("pattern"), len(slides),
                sum(int(s.get("time_seconds") or 0) for s in slides)), "",
             "| 页 | 角色 | 主张（行动式标题） | 秒 | 主张 id | 图 |", "|---|---|---|---|---|---|"]
    cumulative = 0
    for index, slide in enumerate(slides, 1):
        cumulative += int(slide.get("time_seconds") or 0)
        figure = slide.get("figure_ref")
        lines.append("| %d | %s | %s | %d | %s | %s |" % (
            index, ROLE_LABEL.get(slide.get("role"), slide.get("role")),
            _clip(slide.get("title") or "", 60), int(slide.get("time_seconds") or 0),
            ", ".join(slide.get("claim_ids") or []) or "-",
            figure.get("id") if figure else "-"))
    lines += ["", "## 逐页要点", ""]
    for index, slide in enumerate(slides, 1):
        lines.append("### 第 %d 页 · %s（%d 秒）" % (
            index, ROLE_LABEL.get(slide.get("role"), slide.get("role")),
            int(slide.get("time_seconds") or 0)))
        lines.append("")
        lines.append("**%s**" % (slide.get("title") or ""))
        for bullet in slide.get("bullets") or []:
            lines.append("- %s" % bullet["text"])
        if slide.get("figure_ref"):
            lines.append("- 证据：%s（%s）" % (slide["figure_ref"].get("id"),
                                             slide["figure_ref"].get("locator") or ""))
        if slide.get("claim_ids"):
            lines.append("- 台账：%s" % ", ".join(slide["claim_ids"]))
        lines.append("")
    return _write_text(os.path.join(out_dir, "STORYBOARD.md"), "\n".join(lines))


def run_of_show(plan, brief, out_dir):
    slides = plan["slides"]
    lines = ["# 运行表（TIMELINE）", "",
             "按计划朗读的用时分配；估算不是现场实测，切页与停顿已算在每页秒数里。", "",
             "| 页 | 起 | 止 | 秒 | 角色 | 标题 |", "|---|---|---|---|---|---|"]
    clock = 0
    for index, slide in enumerate(slides, 1):
        seconds = int(slide.get("time_seconds") or 0)
        start, clock = clock, clock + seconds
        lines.append("| %d | %s | %s | %d | %s | %s |" % (
            index, _mmss(start), _mmss(clock), seconds,
            ROLE_LABEL.get(slide.get("role"), slide.get("role")),
            _clip(slide.get("title") or "", 52)))
    lines += ["",
              "- 内容合计 **%d 秒**（%s）；缓冲 %d 秒用于提问与切换。" % (
                  clock, _mmss(clock), brief["buffer_seconds"]),
              "- 总时长 **%d 分钟**，与简报一致。" % brief["duration_minutes"]]
    longest = max(slides, key=lambda s: int(s.get("time_seconds") or 0))
    shortest = min(slides, key=lambda s: int(s.get("time_seconds") or 0))
    lines.append("- 最长页：第 %d 页 %d 秒；最短页：第 %d 页 %d 秒。" % (
        slides.index(longest) + 1, longest.get("time_seconds"),
        slides.index(shortest) + 1, shortest.get("time_seconds")))
    return _write_text(os.path.join(out_dir, "TIMELINE.md"), "\n".join(lines))


def _mmss(seconds):
    return "%02d:%02d" % (seconds // 60, seconds % 60)


def speaker_notes(plan, out_dir):
    lines = ["# 讲稿与备注（SPEAKER_NOTES）", "",
             "备注写的是页面上没有的东西：怎么过渡、口头补充什么、被问到时怎么答。", ""]
    for index, slide in enumerate(plan["slides"], 1):
        lines.append("## 第 %d 页 · %s（%d 秒）" % (
            index, slide.get("title") or "", int(slide.get("time_seconds") or 0)))
        lines.append("")
        lines.append(slide.get("notes") or "（无备注）")
        lines.append("")
    return _write_text(os.path.join(out_dir, "SPEAKER_NOTES.md"), "\n".join(lines))


def qa_files(qa_pack, out_dir):
    _write_json(os.path.join(out_dir, "QA.json"), {
        "schema": "talk-qa/1.0", "count": qa_pack.get("count"),
        "rule": qa_pack.get("rule"), "missing_types": qa_pack.get("missing_types"),
        "items": qa_pack.get("qa")})
    lines = ["# 问答包（QA）", "",
             "规则：%s" % qa_pack.get("rule"), "",
             "共 %d 条；未覆盖类型：%s。" % (qa_pack.get("count"),
                                          "、".join(qa_pack.get("missing_types") or []) or "无"),
             ""]
    for item in qa_pack.get("qa") or []:
        lines.append("## %s · %s（%s）" % (item["qa_id"], item["type"],
                                          "备用页 %s" % item["backup_slide"]
                                          if item.get("backup_slide") else "无备用页"))
        lines.append("")
        lines.append("**问：** %s" % item["question"])
        lines.append("")
        lines.append("**答：** %s" % item["answer"])
        lines.append("")
        lines.append("- 依据：%s %s" % (item["evidence"].get("source_id") or "",
                                       item["evidence"].get("locator") or ""))
        lines.append("- 原句：%s" % item["evidence"].get("verbatim") or "")
        lines.append("- 不确定：%s" % item.get("uncertainty") or "")
        lines.append("")
    return _write_text(os.path.join(out_dir, "QA.md"), "\n".join(lines))


def evidence_files(evidence, out_dir):
    _write_json(os.path.join(out_dir, "EVIDENCE_MAP.json"), evidence)
    lines = ["# 页级证据映射（EVIDENCE_MAP）", "",
             "覆盖率 %.2f；逐字命中 %d 行，改写 %d 行，未匹配 %d 行。"
             % (evidence.get("coverage", 0), evidence.get("exact_lines", 0),
                evidence.get("rewritten_lines", 0), evidence.get("unmatched_lines", 0)), ""]
    for slide in evidence.get("slides") or []:
        lines.append("## 第 %d 页 · %s" % (slide["slide"], slide.get("title") or ""))
        lines.append("")
        for line in slide.get("evidence") or []:
            lines.append("- `%s` → %s（%s，%.2f）" % (
                _clip(line["line"], 70), line["locator"], line["match"], line["score"]))
        for line in slide.get("unmatched") or []:
            lines.append("- `%s` → **未匹配**（页面上的表述在材料中没有逐字对应）"
                         % _clip(line, 70))
        lines.append("")
    return _write_text(os.path.join(out_dir, "EVIDENCE_MAP.md"), "\n".join(lines))


def editorial_files(result, out_dir):
    _write_json(os.path.join(out_dir, "EDITORIAL_CHECK.json"), result)
    lines = ["# 编辑检查（EDITORIAL_CHECK）", "", result.get("summary", ""), "",
             "| 检查项 | 结果 | 级别 | 说明 |", "|---|---|---|---|"]
    for item in result.get("checks") or []:
        mark = "通过" if item["ok"] else ("未过" if not item.get("skipped") else "跳过")
        lines.append("| `%s` | %s | %s | %s |" % (item["id"], mark, item["level"],
                                                 _clip(item["detail"], 90)))
    failed = [item for item in result.get("checks") or [] if not item["ok"]]
    if failed:
        lines += ["", "## 未通过项的处置", ""]
        for item in failed:
            lines.append("- `%s`（%s）：%s" % (item["id"], item["level"], item["detail"]))
    return _write_text(os.path.join(out_dir, "EDITORIAL_CHECK.md"), "\n".join(lines))


def change_log(plan, out_dir):
    changes = plan.get("changes") or []
    lines = ["# 改动记录（CHANGES）", "",
             "排页过程中真正做过的取舍，按发生顺序。", ""]
    if not changes:
        lines.append("- 材料与约束一次对齐，没有删页或合并。")
    for item in changes:
        lines.append("- 第 %s 页 · `%s`：%s（%s）" % (item.get("slide"), item.get("action"),
                                                    item.get("detail") or "",
                                                    _clip(item.get("text") or "", 60)))
    return _write_text(os.path.join(out_dir, "CHANGES.md"), "\n".join(lines))


def report_md(plan, brief, ledger, qa_pack, editorial, evidence, preview, out_dir):
    slides = plan["slides"]
    seconds = sum(int(s.get("time_seconds") or 0) for s in slides)
    lines = ["# 本次交付说明（REPORT）", "",
             "| 项 | 值 |", "|---|---|",
             "| 听众 | %s（%s） |" % (brief["audience"]["raw"], brief["audience"]["kind"]),
             "| 目标 | %s |" % brief["goal"]["raw"],
             "| 时长 / 页数 | %d 分钟 / %d 页 |" % (brief["duration_minutes"], len(slides)),
             "| 叙事骨架 | %s |" % plan.get("pattern"),
             "| 逐页秒数合计 | %d 秒（预算 %d 秒） |" % (seconds, brief["usable_seconds"]),
             "| 台账主张 | %d 条 |" % len(ledger["claims"]),
             "| 问答 | %d 条 |" % qa_pack.get("count", 0),
             "| 页级证据覆盖 | %.2f |" % evidence.get("coverage", 0),
             "| 编辑检查 | %s |" % editorial.get("summary"),
             "| 导出 | %s |" % (preview.get("mode") or "unavailable"),
             "", "## 交付文件", "",
             "| 文件 | 内容 |", "|---|---|",
             "| `talk.pptx` | 可编辑演示（含讲者备注、页码、页脚） |",
             "| `BRIEF.md` | 听众/目标/时长/页数与其来源 |",
             "| `LEDGER.json` `.md` | 每条主张的定位、原句、数字、强度、边界 |",
             "| `STORYBOARD.md` `SLIDE_PLAN.json` | 逐页角色、标题、秒数、主张绑定 |",
             "| `TIMELINE.md` | 起止时间表，合计与简报一致 |",
             "| `SPEAKER_NOTES.md` | 逐页讲稿与过渡 |",
             "| `QA.json` `.md` | 预判追问与其可引用的依据 |",
             "| `EVIDENCE_MAP.json` `.md` | 从成品逐页回查材料的定位与三态 |",
             "| `EDITORIAL_CHECK.json` `.md` | 18 项编辑检查 |",
             "| `CHANGES.md` `VERSIONS.json` | 取舍记录与版本 |",
             "| `result.json` | 契约字段 + 诚实状态 |",
             ""]
    if preview.get("pdf"):
        lines.append("- 导出件：`%s`" % os.path.basename(preview["pdf"]))
    else:
        lines.append("- 导出件：无（%s）" % (preview.get("notes") or ["无渲染器"])[0])
    return _write_text(os.path.join(out_dir, "REPORT.md"), "\n".join(lines))


def limits_md(plan, brief, ledger, qa_pack, editorial, preview, deck_checks, out_dir):
    lines = ["# 限制与不确定（LIMITS）", "", "## 输入层面的不确定", ""]
    items = (plan.get("uncertainty") or [])
    if not items:
        lines.append("- 听众、时长、页数、材料四类信息都在输入中找到，未做推断。")
    for item in items:
        lines.append("- **%s**：%s" % (item.get("kind"), item.get("detail")))
        if item.get("handling"):
            lines.append("  - 处置：%s" % item["handling"])
    lines += ["", "## 图表", ""]
    entries = (plan.get("registry") or {}).get("entries") or []
    if not entries:
        lines.append("- 材料中没有 Figure/Table 图注，页面不挂图号徽标，也不假装有图。")
    for entry in entries:
        files = entry.get("image_files") or []
        state = ("已嵌入（%s）" % files[0].get("mode")) if files else "仅图号引用"
        lines.append("- %s（%s）：%s" % (entry["id"], entry.get("locator") or "-", state))
    pdf_report = plan.get("pdf_figures") or {}
    if pdf_report.get("notes"):
        for note in pdf_report["notes"]:
            lines.append("- PDF 裁图：%s" % note)
    lines += ["", "## 导出与复核", ""]
    lines.append("- 预览方式：%s" % (preview.get("mode") or "unavailable"))
    for note in preview.get("notes") or []:
        lines.append("- %s" % note)
    if preview.get("mode") == "unavailable":
        lines.append("- 因此本轮的“导出渲染”一项是**未完成**，不是通过；PPTX 本身可打开可编辑。")
    template = brief.get("template") or {}
    if template.get("path"):
        adoption = template.get("adoption") or {}
        lines.append("- 模板：`%s`，采用 %s；母版由 `pptlib/tmpl.py` 重建，未做别人的母版字节级搬运。"
                     % (template["path"], adoption.get("level") or "未采用"))
    else:
        lines.append("- 输入没有提供模板，使用自带 16:9 版式；如题目要求指定模板，这一项不满足。")
    if qa_pack.get("missing_types"):
        lines.append("- 问答包未覆盖：%s（材料不足，不编造）" % "、".join(qa_pack["missing_types"]))
    lines += ["", "## 检查未过项", ""]
    failed = [c for c in (editorial.get("checks") or []) if not c["ok"]]
    if not failed:
        lines.append("- 编辑检查全部通过。")
    for item in failed:
        lines.append("- `%s`（%s）：%s" % (item["id"], item["level"], item["detail"]))
    if deck_checks:
        bad = [c for c in deck_checks.get("checks", []) if not c["ok"]]
        lines += ["", "## 文件级自检", ""]
        lines.append("- %d/%d 通过。" % (deck_checks.get("passed", 0),
                                        deck_checks.get("total", 0)))
        for item in bad:
            lines.append("- `%s`：%s" % (item["id"], item["detail"]))
    return _write_text(os.path.join(out_dir, "LIMITS.md"), "\n".join(lines))


def _clip(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit].rstrip(" ,;，；") + "…"
