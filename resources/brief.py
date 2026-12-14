"""Read the talk's three fixed numbers before writing a single slide.

A talk is a sequence of claims under a time budget delivered to a specific
audience, so the first object the pipeline builds is not a slide but a *brief*:
who is in the room, what they must be able to decide afterwards, how long the
talk is and how many pages it may have.  Every later stage reads this, and no
stage is allowed to invent a number this file did not fix.

The brief is also where honesty is cheapest: an audience or a duration the
input never states is recorded as `inferred` with the sentence that suggested
it, and lands in `uncertainty` instead of quietly becoming a fact.
"""

import json
import os
import re

DEFAULT_MINUTES = 12
DEFAULT_SLIDES = 12
MINUTES_RANGE = (3, 90)
SLIDES_RANGE = (4, 40)

# Contract keys that mean the same thing in different cases.  Ordered because
# the first hit wins: an explicit `slide_count` beats `max_slides`.
MINUTE_KEYS = ("duration_minutes", "duration_min", "minutes", "duration", "talk_minutes",
               "time_limit_min", "time_limit", "时长", "报告时长")
SLIDE_KEYS = ("slide_count", "slides", "num_slides", "page_count", "pages",
              "max_slides", "slide_limit", "页数", "幻灯片", "张数")
AUDIENCE_KEYS = ("audience", "audience_desc", "target_audience", "listeners", "audience_type",
                 "听众", "受众", "面向对象")
GOAL_KEYS = ("goal", "objective", "purpose", "aim", "takeaway", "goal_desc", "目标")
LANG_KEYS = ("language", "lang", "locale", "语言")
TEMPLATE_KEYS = ("template", "template_path", "template_file", "master", "模板", "模板文件")

# Audience kind decides the narrative pattern (see narrative.PATTERNS).
AUDIENCE_CUES = (
    ("review", ("评审", "评委", "专家组", "reviewer", "panel", "grant", "基金", "结题")),
    ("defense", ("答辩", "thesis defense", "dissertation", "viva", "学位")),
    ("journal_club", ("journal club", "文献", "读书会", "paper reading", "组内分享文献")),
    ("group_meeting", ("组会", "课题组", "group meeting", "lab meeting", "进度", "周报")),
    ("teaching", ("学生", "课堂", "教学", "students", "lecture", "tutorial", "本科生")),
    ("interdisciplinary", ("跨学科", "非本领域", "general audience", "interdisciplinary",
                          "不同领域", "外行", "broader audience")),
    ("conference", ("会议", "conference", "symposium", "分会场", "poster", "学术报告")),
)

# What each kind of room actually decides, used when the input states an
# audience but not a goal.  These are defaults, always marked `inferred`.
GOAL_BY_KIND = {
    "review": "让评审认可结论的证据强度与边界，并同意下一步",
    "defense": "让答辩委员会认可贡献的新颖性与有效性边界",
    "journal_club": "让听众判断这篇论文的证据是否支撑其结论",
    "group_meeting": "让合作者理解当前进度、风险与下一步分工",
    "teaching": "让没有背景的听众理解问题、方法与一个可复述的结论",
    "interdisciplinary": "让非本领域听众理解问题价值与结论含义",
    "conference": "让同行记住一个主张，并相信它由数据支撑",
    "unspecified": "让听众理解研究问题、方法与结论的可信程度",
}

PRIOR_KNOWLEDGE = {
    "review": "熟悉本领域方法，会追问对照、样本量与统计",
    "defense": "熟悉领域背景，重点审查创新性与有效性威胁",
    "journal_club": "熟悉领域但未读此文，关注设计是否支撑结论",
    "group_meeting": "熟悉本组工作与方法细节，关注进度与阻塞",
    "teaching": "缺少领域背景，需要术语解释与动机铺垫",
    "interdisciplinary": "有科学素养但非本领域，需要类比与量化结论",
    "conference": "同行，熟悉背景，关注新意与可复现性",
    "unspecified": "未知，按同行默认处理",
}


def _flatten(value):
    """Contract values may be str, number, list or dict; compare as text."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " ".join(_flatten(v) for v in value)
    if isinstance(value, dict):
        return " ".join(_flatten(v) for v in value.values())
    return str(value)


def _first_number(text, unit_pattern):
    match = re.search(r"(\d{1,3})\s*(?:%s)" % unit_pattern, text or "", re.I)
    return int(match.group(1)) if match else None


def _minutes_from(text):
    """'12-minute talk', '12 分钟', 'a 15 min slot', '半小时'."""
    if not text:
        return None
    if re.search(r"半\s*小时", text):
        return 30
    found = _first_number(text, r"minutes?|mins?|分钟|分\b")
    if found:
        return found
    found = _first_number(text, r"hours?|小时")
    if found:
        return found * 60
    return None


def _slides_from(text):
    """'12 slides', '10 页', 'at most 8 pages', '不超过 15 张'."""
    if not text:
        return None
    match = re.search(r"(\d{1,2})\s*(?:slides?|pages?|页|张)", text, re.I)
    return int(match.group(1)) if match else None


def _pick(contract, keys):
    for key in keys:
        for actual in contract:
            if actual.lower() == key.lower() and contract[actual] not in (None, "", []):
                return contract[actual], actual
    # then a substring pass, so `talk_duration_minutes` still counts
    for key in keys:
        for actual in contract:
            if key.lower() in actual.lower() and contract[actual] not in (None, "", []):
                return contract[actual], actual
    return None, None


def audit(contract):
    """Contract fields that look like the constraints, for the record."""
    out = []
    for key, value in sorted(contract.items()):
        low = key.lower()
        if any(token in low for token in ("audience", "minute", "duration", "slide", "page",
                                          "time", "goal", "objective", "template", "language",
                                          "听众", "时长", "页", "目标", "模板")):
            out.append({"field": key, "value": _flatten(value)[:200]})
    return out


def classify_audience(text):
    low = (text or "").lower()
    for kind, cues in AUDIENCE_CUES:
        if any(cue in low for cue in cues):
            return kind
    return "unspecified"


def language_of(text):
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    if cjk == 0 and latin == 0:
        return "zh"
    return "zh" if cjk >= latin * 0.25 else "en"


def _find_template(scan):
    """Any .pptx/.potx in the input, preferring names that say template."""
    found = []
    for rel in scan.get("files") or []:
        low = rel.lower()
        if low.endswith((".pptx", ".potx", ".pptm")):
            found.append(rel)
    if not found:
        return ""
    found.sort(key=lambda p: (0 if "templ" in p.lower() or "master" in p.lower() else 1, len(p)))
    return found[0]


def build(scan):
    """The brief, plus the uncertainty entries it had to create."""
    contract = scan.get("contract") or {}
    task = scan.get("task") or ""
    blob = " ".join([task] + [_flatten(v) for v in contract.values()])
    uncertainty = []
    constraints = []

    audience_raw, audience_field = _pick(contract, AUDIENCE_KEYS)
    audience_text = _flatten(audience_raw).strip()
    if not audience_text:
        # fall back to a task sentence that names the room
        match = re.search(r"(?:面向|听众是|听众为|to (?:a|an|the)|for (?:a|an))([^。.;\n]{4,80})",
                          task)
        if match:
            audience_text = match.group(1).strip()
            audience_field = "task.md"
    kind = classify_audience(audience_text or blob)
    if not audience_text:
        audience_text = "未在输入中明确（按同行默认）"
        uncertainty.append({"kind": "audience_unspecified",
                            "detail": "case.json 与 task.md 都没有给出听众描述。",
                            "handling": "按同行听众处理，并在 BRIEF 中标为 inferred。"})
    constraints.append({"name": "audience", "value": audience_text,
                        "source": audience_field or "inferred"})

    goal_raw, goal_field = _pick(contract, GOAL_KEYS)
    goal_text = _flatten(goal_raw).strip()
    if not goal_text:
        match = re.search(r"(?:目标是|目标是让|目的是|so that|goal[:：])\s*([^。;\n]{6,120})",
                          task, re.I)
        goal_text = match.group(1).strip() if match else ""
        goal_field = "task.md" if goal_text else ""
    if not goal_text:
        goal_text = GOAL_BY_KIND.get(kind, GOAL_BY_KIND["unspecified"])
        goal_field = "inferred:%s" % kind
        uncertainty.append({"kind": "goal_inferred",
                            "detail": "输入没有写明汇报要达成的判断，按听众类型推断。",
                            "handling": "BRIEF 中标为 inferred，结论页围绕该判断组织。"})
    constraints.append({"name": "goal", "value": goal_text, "source": goal_field or "inferred"})

    minutes_raw, minutes_field = _pick(contract, MINUTE_KEYS)
    minutes = None
    if minutes_raw is not None:
        found = _first_number(_flatten(minutes_raw), r"\d*")
        try:
            minutes = int(float(re.sub(r"[^0-9.]", "", _flatten(minutes_raw)) or 0)) or None
        except Exception:
            minutes = found
    if not minutes:
        minutes = _minutes_from(task)
        minutes_field = "task.md" if minutes else ""
    if not minutes:
        minutes = DEFAULT_MINUTES
        uncertainty.append({"kind": "duration_unspecified",
                            "detail": "输入没有给出讲述时长。",
                            "handling": "按 %d 分钟默认值排时，并在 TIMELINE 标注。" % DEFAULT_MINUTES})
    minutes = max(MINUTES_RANGE[0], min(MINUTES_RANGE[1], int(minutes)))
    constraints.append({"name": "duration_minutes", "value": minutes,
                        "source": minutes_field or "default"})

    slides_raw, slides_field = _pick(contract, SLIDE_KEYS)
    slides = None
    if slides_raw is not None:
        try:
            slides = int(float(re.sub(r"[^0-9.]", "", _flatten(slides_raw)) or 0)) or None
        except Exception:
            slides = _slides_from(_flatten(slides_raw))
    if not slides:
        slides = _slides_from(task)
        slides_field = "task.md" if slides else ""
    if not slides:
        slides = max(5, min(DEFAULT_SLIDES, minutes))
        uncertainty.append({"kind": "slide_count_unspecified",
                            "detail": "输入没有给出页数上限。",
                            "handling": "按每分钟约一页推算 %d 页。" % slides})
    slides = max(SLIDES_RANGE[0], min(SLIDES_RANGE[1], int(slides)))
    constraints.append({"name": "slide_count", "value": slides,
                        "source": slides_field or "derived"})

    lang_raw, lang_field = _pick(contract, LANG_KEYS)
    language = _flatten(lang_raw)[:5].lower() or language_of(task or audience_text)
    if language.startswith("en"):
        language = "en"
    else:
        language = "zh"
    constraints.append({"name": "language", "value": language, "source": lang_field or "detected"})

    template_rel = ""
    template_raw, template_field = _pick(contract, TEMPLATE_KEYS)
    if template_raw:
        candidate = _flatten(template_raw)
        for rel in scan.get("files") or []:
            if rel.replace("\\", "/").endswith(candidate.replace("\\", "/").lstrip("./")):
                template_rel = rel
                break
    if not template_rel:
        template_rel = _find_template(scan)
        template_field = "input file" if template_rel else ""

    # Time arithmetic: the buffer is deducted once, never per slide.  A 12-minute
    # talk is 11 minutes of content, and 12 pages is therefore 55 s each.
    buffer_seconds = 60 if minutes >= 8 else 30
    usable = minutes * 60 - buffer_seconds
    per_slide = round(usable / float(slides), 1)

    brief = {
        "case_id": scan.get("case_id") or "",
        "audience": {"raw": audience_text, "kind": kind,
                     "prior_knowledge": PRIOR_KNOWLEDGE.get(kind, PRIOR_KNOWLEDGE["unspecified"]),
                     "source": audience_field or "inferred"},
        "goal": {"raw": goal_text, "source": goal_field or "inferred",
                 "checkable": bool(goal_field and not goal_field.startswith("inferred"))},
        "duration_minutes": minutes,
        "slide_count": slides,
        "buffer_seconds": buffer_seconds,
        "usable_seconds": usable,
        "seconds_per_slide": per_slide,
        "language": language,
        "template": {"path": template_rel,
                     "declared_in_contract": bool(template_field and template_field != "input file"),
                     "canvas": None, "fonts": None, "layouts": 0, "adopted": False},
        "constraints": constraints,
        "contract_fields": audit(contract),
        "uncertainty": uncertainty,
        "pace_note": ("每页 %.1f 秒；低于 20 秒的页面需要合并，高于 150 秒需要拆分"
                      % per_slide),
    }
    return brief


def timing_violations(brief):
    """Pages outside the human-plausible band, as (kind, seconds) pairs."""
    out = []
    per = brief["seconds_per_slide"]
    if per < 20:
        out.append(("too_dense", per))
    if per > 150:
        out.append(("too_sparse", per))
    return out


def write(brief, out_dir, name="BRIEF.json"):
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(brief, handle, ensure_ascii=False, indent=2)
    return path
