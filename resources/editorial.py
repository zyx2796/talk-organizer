"""Editorial checks: the ones a reader would catch, run before the reader does.

These are not file-format checks (validate.py owns those: zip integrity, text
editability, number traceability).  They are checks on the *editorial decisions*:
does the count match the brief, do the times add up, is every title a claim, is
every claim used, does each page say where it comes from, is there a limitation
page, do the notes add anything, can the Q&A be answered from the ledger.

A failing check is written down, not hidden: `ok=false` with a level, and the
result.json status drops to partial.  A check that cannot be evaluated is
reported as skipped, never as passed.
"""

import re

TITLE_ROLES = ("title", "provenance")
CONTENT_ROLES = ("question", "approach", "method", "result", "limitation", "conclusion",
                 "provenance", "qa_backup", "notice")
BANNED = {"methods", "method", "results", "result", "background", "introduction",
          "discussion", "conclusion", "outline", "agenda",
          "方法", "结果", "背景", "引言", "讨论", "结论", "目录", "提纲"}
TRANSITION_CUES = ("过渡", "下一页", "接下来", "next", "then", "leads into")
BACKUP_CUES = ("追问", "提问", "可能的问", "question", "q&a", "qa", "objection")

STOP = set("""a an the of and or to in on for with by as at from is are was were be been
this that these those it its we our they their than then so such not no can may might
the a 与 和 的 了 是 在 这 那 我 我们 他 它 及 或 等 中 为 对 从 到 有 无 可以 可能""".split())


def _tokens(text):
    out = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9\-]+|[\u4e00-\u9fff]{2,4}", str(text or "").lower()):
        if token not in STOP and len(token) > 1:
            out.append(token)
    return out


def _overlap(a, b):
    left, right = set(_tokens(a)), set(_tokens(b))
    if not left or not right:
        return 0.0
    return len(left & right) / float(min(len(left), len(right)))


def _check(cid, ok, level, detail, skipped=False):
    return {"id": cid, "ok": bool(ok), "level": level, "detail": detail,
            "skipped": bool(skipped)}


def check(plan, ledger, brief, qa_pack, preview=None, deck_checks=None, evidence=None):
    slides = plan["slides"]
    limit = int(brief["slide_count"])
    usable = int(brief["usable_seconds"])
    checks = []

    # 1 -- the count is a constraint, not a target
    count = len(slides)
    checks.append(_check("fixed_slide_count", count == limit, "error",
                         "%d 页，硬约束 %d 页" % (count, limit)))

    # 2 -- time sums to the content budget (buffer already deducted once)
    total = sum(int(slide.get("time_seconds") or 0) for slide in slides)
    checks.append(_check("timing_sums_to_budget", abs(total - usable) <= 2, "error",
                         "逐页合计 %d 秒，内容预算 %d 秒（%d 分钟减 %d 秒缓冲）"
                         % (total, usable, brief["duration_minutes"], brief["buffer_seconds"])))

    # 3 -- no page is un-speakable
    outside = [("%d" % index, slide.get("time_seconds"))
               for index, slide in enumerate(slides, 1)
               if not 20 <= int(slide.get("time_seconds") or 0) <= 150]
    checks.append(_check("timing_per_page_plausible", not outside, "warn",
                         "秒数超出 20–150 秒的页：%s" % (outside or "无")))

    # 4 -- titles are claims, not section labels
    bad = []
    for index, slide in enumerate(slides, 1):
        title = (slide.get("title") or "").strip()
        if not title:
            bad.append("%d:空标题" % index)
            continue
        if title.lower().strip(":：") in BANNED:
            bad.append("%d:章节名" % index)
        if len(title) > 86:
            bad.append("%d:过长(%d)" % (index, len(title)))
    checks.append(_check("action_titles", not bad, "error",
                         "违反行动式标题的页：%s" % (", ".join(bad) or "无")))

    # 5 -- roles come from the talk vocabulary
    allowed = set(CONTENT_ROLES) | {"title"}
    odd = ["%d:%s" % (i, s.get("role")) for i, s in enumerate(slides, 1)
           if s.get("role") not in allowed]
    checks.append(_check("roles_not_paper_sections", not odd, "error",
                         "非法角色：%s" % (", ".join(odd) or "无")))

    # 6 -- every content page cites at least one ledger row
    uncovered = []
    for index, slide in enumerate(slides, 1):
        if slide.get("role") == "title":
            continue
        if slide.get("role") in ("provenance", "qa_backup", "notice"):
            continue
        if not slide.get("claim_ids"):
            uncovered.append(index)
    checks.append(_check("reverse_coverage_every_page", not uncovered, "error",
                         "没有主张绑定的页：%s" % (uncovered or "无")))

    # 7 -- every ledger row is on a page, in the Q&A, or explicitly deferred
    on_slides = set()
    for slide in slides:
        on_slides.update(slide.get("claim_ids") or [])
    in_qa = set()
    for item in (qa_pack or {}).get("qa", []):
        in_qa.update(item.get("claim_ids") or [])
    deferred = {row["claim_id"] for row in plan.get("deferred_claims") or []}
    real = [row["claim_id"] for row in ledger["claims"]
            if not row["claim_id"].startswith("c_")]
    orphans = [cid for cid in real if cid not in on_slides and cid not in in_qa
               and cid not in deferred]
    checks.append(_check("forward_coverage_every_claim", not orphans, "error",
                         "既未上页、也未进问答、也未登记的台账行：%s" % (orphans or "无")))

    # 8 -- a key number belongs to one page, with one value
    per_slide = {}
    for index, slide in enumerate(slides, 1):
        title = slide.get("title") or ""
        for number in slide.get("numbers") or []:
            if number["value"] in title:
                per_slide.setdefault(number["value"], []).append(index)
    shared = {value: pages for value, pages in per_slide.items() if len(set(pages)) > 1}
    checks.append(_check("key_numbers_appear_once", not shared, "warn",
                         "同一数字出现在多页：%s" % (shared or "无")))

    # 9 -- the limitation page is not optional
    has_limit = any(slide.get("role") == "limitation" for slide in slides)
    checks.append(_check("limitation_page_present", has_limit, "error",
                         "限制页：%s" % ("有" if has_limit else "缺失")))

    # 10 -- notes add delivery value: transition, emphasis, likely question
    thin, no_cue = [], []
    for index, slide in enumerate(slides, 1):
        notes = (slide.get("notes") or "").strip()
        if len(notes) < 40:
            thin.append(index)
            continue
        low = notes.lower()
        if not any(cue in low for cue in TRANSITION_CUES) and not any(
                cue in low for cue in BACKUP_CUES):
            no_cue.append(index)
    checks.append(_check("notes_have_delivery_value", not thin, "error",
                         "备注过短（<40 字）的页：%s" % (thin or "无")))
    checks.append(_check("notes_mention_transition_or_qa", not no_cue, "warn",
                         "备注缺过渡/追问提示的页：%s" % (no_cue or "无")))

    # 11 -- notes must not repeat the slide
    repeated = []
    for index, slide in enumerate(slides, 1):
        bullets = " ".join(b["text"] for b in slide.get("bullets") or [])
        if bullets and _overlap(slide.get("notes") or "", bullets) >= 0.8:
            repeated.append(index)
    checks.append(_check("notes_not_repeating_slide", not repeated, "warn",
                         "备注与页面文字几乎相同的页：%s" % (repeated or "无")))

    # 12 -- the Q&A pack exists, is bound, and covers the two hostile questions
    items = (qa_pack or {}).get("qa") or []
    types = {item.get("type") for item in items}
    unbound = [item["qa_id"] for item in items if not item.get("claim_ids")]
    hostile_ok = {"confound", "generalisation"} <= types
    checks.append(_check("qa_pack_size", 5 <= len(items) <= 8, "error",
                         "问答 %d 条（要求 5–8 条）" % len(items)))
    checks.append(_check("qa_answers_bound_to_source", not unbound, "error",
                         "没有绑定台账行的问答：%s" % (unbound or "无")))
    checks.append(_check("qa_covers_hostile_questions", hostile_ok, "warn",
                         "覆盖机制性追问与推广性追问：%s；已有类型 %s"
                         % ("是" if hostile_ok else "否", sorted(types))))

    # 13 -- the audience and the goal are visible in the talk, not only in metadata
    title_slide = next((s for s in slides if s.get("role") == "title"), {})
    subtitle = title_slide.get("subtitle") or ""
    audience_visible = _overlap(subtitle + " " + (title_slide.get("meta") or ""),
                                brief["audience"]["raw"]) > 0.12
    goal_text = brief["goal"]["raw"]
    visible = any(_overlap(" ".join([s.get("notes") or "", s.get("title") or "",
                                     s.get("subtitle") or "", s.get("meta") or ""]),
                           goal_text) > 0.1
                  for s in slides if s.get("role") in ("conclusion", "title"))
    checks.append(_check("audience_on_title_page", audience_visible, "warn",
                         "题目页写明听众与时长：%s" % ("是" if audience_visible else "否")))
    checks.append(_check("goal_visible_in_narrative", visible, "warn",
                         "目标出现在结论页或开场：%s" % ("是" if visible else "否")))

    # 14 -- figure references resolve, and a page that names a figure shows one
    registry = {entry["id"] for entry in (plan.get("registry") or {}).get("entries") or []}
    dangling, missing_bitmap = [], []
    for index, slide in enumerate(slides, 1):
        figure = slide.get("figure_ref")
        if figure and figure.get("id") not in registry:
            dangling.append("%d:%s" % (index, figure.get("id")))
        text = " ".join([slide.get("title") or ""] +
                        [b["text"] for b in slide.get("bullets") or []])
        if re.search(r"(?:Fig(?:ure)?\.?|图)\s*\d", text) and not figure:
            missing_bitmap.append(index)
    checks.append(_check("figure_references_resolve", not dangling, "error",
                         "引用了台账中不存在的图：%s" % (dangling or "无")))
    checks.append(_check("figure_mention_has_exhibit", not missing_bitmap, "warn",
                         "正文提到图号但该页未绑定图：%s" % (missing_bitmap or "无")))

    # 14b -- the boxes the writer uses must not collide, and must stay on the page
    try:
        from pptlib import tmpl
        overlaps, outside = [], []
        for index, slide in enumerate(slides, 1):
            layout = slide.get("layout") or "content"
            if layout not in ("content", "statement", "title"):
                continue
            geo = tmpl.geometry(layout, bool(slide.get("figure_ref")))
            boxes = {name: box for name, box in geo.items() if isinstance(box, dict)}
            for name, box in boxes.items():
                if (box["x"] < -0.01 or box["y"] < -0.01 or
                        box["x"] + box["w"] > tmpl.CANVAS_IN[0] + 0.01 or
                        box["y"] + box["h"] > tmpl.CANVAS_IN[1] + 0.01):
                    outside.append("%d:%s" % (index, name))
            if slide.get("figure_ref") and "body" in boxes and "pic" in boxes:
                a, b = boxes["body"], boxes["pic"]
                if (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and
                        a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]):
                    overlaps.append(index)
        checks.append(_check("layout_boxes_do_not_overlap", not overlaps, "error",
                             "正文框与图框重叠的页：%s" % (overlaps or "无")))
        checks.append(_check("layout_within_canvas", not outside, "error",
                             "越出画布的框：%s" % (outside or "无")))
    except Exception as error:                     # noqa: BLE001
        checks.append(_check("layout_boxes_do_not_overlap", False, "warn",
                             "版面检查未执行：%s" % str(error)[:120], skipped=True))

    # 14b -- the boxes the writer uses must not collide, and must stay on the page
    try:
        from pptlib import tmpl
        overlaps, outside = [], []
        for index, slide in enumerate(slides, 1):
            layout = slide.get("layout") or "content"
            if layout not in ("content", "statement", "title"):
                continue
            geo = tmpl.geometry(layout, bool(slide.get("figure_ref")))
            boxes = {name: box for name, box in geo.items() if isinstance(box, dict)}
            for name, box in boxes.items():
                if (box["x"] < -0.01 or box["y"] < -0.01 or
                        box["x"] + box["w"] > tmpl.CANVAS_IN[0] + 0.01 or
                        box["y"] + box["h"] > tmpl.CANVAS_IN[1] + 0.01):
                    outside.append("%d:%s" % (index, name))
            if slide.get("figure_ref") and "body" in boxes and "pic" in boxes:
                a, b = boxes["body"], boxes["pic"]
                if (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and
                        a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]):
                    overlaps.append(index)
        checks.append(_check("layout_boxes_do_not_overlap", not overlaps, "error",
                             "正文框与图框重叠的页：%s" % (overlaps or "无")))
        checks.append(_check("layout_within_canvas", not outside, "error",
                             "越出画布的框：%s" % (outside or "无")))
    except Exception as error:                     # noqa: BLE001
        checks.append(_check("layout_boxes_do_not_overlap", False, "warn",
                             "版面检查未执行：%s" % str(error)[:120], skipped=True))

    # 15 -- template adoption is recorded, and a declared template is really used
    template = (brief.get("template") or {})
    declared = bool(template.get("path"))
    adopted = bool(template.get("adopted"))
    checks.append(_check("template_constraint_recorded", (not declared) or adopted, "error",
                         "模板 %s，采用方式 %s" % (template.get("path") or "无（自带版式）",
                                              "adopted" if adopted else "not adopted")))

    # 16 -- export actually produced a preview
    preview = preview or {}
    produced = bool(preview.get("pdf") or preview.get("png"))
    checks.append(_check("render_export_available", produced, "warn",
                         "导出：%s" % (preview.get("mode") or "unavailable")))

    # 17 -- every claim on a page carries a locator
    no_locator = []
    for slide in slides:
        for item in slide.get("items") or []:
            source = item.get("source") or {}
            if not (source.get("locator") or source.get("source_id")):
                no_locator.append(item.get("claim_id"))
    checks.append(_check("claims_carry_locator", not no_locator, "error",
                         "缺定位的主张：%s" % (no_locator or "无")))

    # 18 -- inherited: the deck itself re-opens and traces its numbers
    if deck_checks:
        failed = [c for c in deck_checks.get("checks", [])
                  if not c["ok"] and c["level"] == "error"]
        checks.append(_check("deck_reopens_and_traces", not failed, "error",
                             "文件级自检 %d/%d 通过；失败：%s"
                             % (deck_checks.get("passed", 0), deck_checks.get("total", 0),
                                ", ".join(c["id"] for c in failed) or "无")))
    if evidence is not None:
        checks.append(_check("evidence_map_coverage", evidence.get("coverage", 0) >= 0.8, "warn",
                             "页级证据覆盖率 %.2f（逐字 %d 行 / 改写 %d 行 / 未匹配 %d 行）"
                             % (evidence.get("coverage", 0), evidence.get("exact_lines", 0),
                                evidence.get("rewritten_lines", 0),
                                evidence.get("unmatched_lines", 0))))

    errors = [c for c in checks if not c["ok"] and c["level"] == "error"]
    warns = [c for c in checks if not c["ok"] and c["level"] == "warn"]
    passed = [c for c in checks if c["ok"]]
    return {
        "schema": "talk-editorial/1.0",
        "checks": checks,
        "total": len(checks),
        "passed": len(passed),
        "failed": len(errors) + len(warns),
        "errors": [c["id"] for c in errors],
        "warnings": [c["id"] for c in warns],
        "verdict": "pass" if not errors else "needs_fix",
        "summary": "%d/%d 项通过；%d 项 error，%d 项 warn"
                   % (len(passed), len(checks), len(errors), len(warns)),
    }
