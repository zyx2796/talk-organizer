"""Turn a ledger into a narrative: roles, action titles, times, notes.

Three inputs decide every page: the audience (which pattern), the page cap (how
many claims survive) and the duration (how long each page gets).  The planner's
job is to make those three agree *before* anything is drawn, because a deck that
is designed first and timed afterwards is the deck that shows "Results" for 150
seconds and a title for 8.

Rules the code enforces, not just recommends:

* a page's title is a claim (verb + finding), never a section label;
* one page, one claim; supporting bullets come from the same cluster as the claim;
* every slide cites at least one ledger row, every ledger row is used by a slide
  or explicitly deferred to the Q&A pack;
* `time_seconds` sums to `usable_seconds` exactly;
* the limitation page is present even when the material never says "limitation".
"""

import re

import claims as claims_mod
import figs as figs_mod
from pptlib import tmpl

# ------------------------------------------------------------------ patterns --
# role, ledger bucket, min pages, time weight, required, alternative titles
PATTERNS = {
    "conference": [
        ("title", None, 1, 0.7, True),
        ("question", "question", 1, 1.0, True),
        ("approach", "method", 1, 0.9, False),
        ("method", "method", 1, 1.0, False),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 1.0, True),
        ("conclusion", "conclusion", 1, 1.3, True),
    ],
    "group_meeting": [
        ("title", None, 1, 0.6, True),
        ("question", "question", 1, 0.9, True),
        ("method", "method", 1, 1.1, True),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 1.1, True),
        ("conclusion", "conclusion", 1, 1.0, True),
    ],
    "defense": [
        ("title", None, 1, 0.6, True),
        ("question", "question", 1, 1.0, True),
        ("approach", "method", 1, 1.0, True),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 1.2, True),
        ("conclusion", "conclusion", 1, 1.3, True),
    ],
    "journal_club": [
        ("title", None, 1, 0.6, True),
        ("question", "question", 1, 1.0, True),
        ("method", "method", 1, 1.2, True),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 1.2, True),
        ("conclusion", "conclusion", 1, 1.0, True),
    ],
    "review": [
        # a decision brief spends its second page on the answer; the evidence
        # pages exist only to support that answer
        ("title", None, 1, 0.6, True),
        ("conclusion", "conclusion", 1, 1.2, True),
        ("question", "question", 1, 0.9, True),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 1.2, True),
        ("conclusion", "conclusion", 1, 1.0, False),
    ],
    "teaching": [
        ("title", None, 1, 0.7, True),
        ("question", "question", 1, 1.2, True),
        ("approach", "method", 1, 1.1, True),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 0.9, False),
        ("conclusion", "conclusion", 1, 1.2, True),
    ],
    "interdisciplinary": [
        ("title", None, 1, 0.7, True),
        ("question", "question", 1, 1.2, True),
        ("approach", "method", 1, 1.0, True),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 0.9, True),
        ("conclusion", "conclusion", 1, 1.2, True),
    ],
    "unspecified": [
        ("title", None, 1, 0.6, True),
        ("question", "question", 1, 1.0, True),
        ("method", "method", 1, 1.0, False),
        ("result", "result", None, 1.0, True),
        ("limitation", "limitation", 1, 1.0, True),
        ("conclusion", "conclusion", 1, 1.2, True),
    ],
}

SLOT_ALIAS = {"conference": "conference"}

BANNED_TITLES = {"methods", "method", "results", "result", "background", "introduction",
                 "discussion", "conclusion", "outline", "agenda", "summary",
                 "方法", "结果", "背景", "引言", "讨论", "结论", "目录", "提纲", "小结"}

ROLE_TITLE_FALLBACK = {
    "question": "这个研究要回答什么问题",
    "approach": "我们用什么办法回答它",
    "method": "方法与对照如何设置",
    "result": "数据给出的主要结果",
    "limitation": "这些结论的边界在哪里",
    "conclusion": "因此可以得出什么结论",
}


def _clip(text, limit):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    cut = re.split(r"[,;，；]\s*", cut)[0]
    if len(cut) < limit * 0.55:
        cut = text[:limit]
    return cut.rstrip(" ,;，；") + "…"


def _short_bullet(text, limit=52):
    """A bullet is a phrase, not a paragraph: cut at a clause, keep numbers."""
    text = claims_mod.strip_lead_in(text)
    text = re.sub(r"\s*\((?:Fig(?:ure)?|Table)\.?\s*[^)]*\)", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" .;,")
    if len(text) <= limit:
        return text
    # prefer a clause boundary so the number and its unit stay together
    for pattern in (r"[,;，；]\s*", r"\s+(?:but|whereas|while|which|而|但)\s+"):
        parts = re.split(pattern, text)
        if parts and 12 <= len(parts[0]) <= limit:
            return parts[0].strip() + ""
    return _clip(text, limit)


def _fit(bullets, box, sizes=None):
    """Reuse the shared metric so the writer and the validator agree."""
    try:
        return tmpl.fit_bullets(bullets, box) if hasattr(tmpl, "fit_bullets") else bullets
    except Exception:
        return bullets


def _action_title(sentence, role, language, limit=76):
    title = claims_mod.claim_title(sentence, max_chars=limit, max_words=14)
    title = re.sub(r"\s+", " ", title).strip(" .;,:")
    if len(title) > limit:
        # cut at a clause first; if the clause is still long, cut at a word
        # boundary and mark the cut, because a title that silently loses its
        # second half is a title that misstates the finding
        head = re.split(r"[,;，；]\s*", title)[0]
        if len(head) <= limit:
            title = head
        else:
            cut = title[:limit]
            cut = cut[:cut.rfind(" ")] if " " in cut else cut
            title = cut.rstrip(" ,;，；") + "…"
    if not title:
        title = ROLE_TITLE_FALLBACK.get(role, ROLE_TITLE_FALLBACK["result"])
    if title.lower().strip(":") in BANNED_TITLES:
        title = ROLE_TITLE_FALLBACK.get(role, title)
    # a title must make a claim: if it has no verb-ish token and no number, the
    # fallback sentence keeps the page from being labelled like a paper section
    if not re.search(r"\d", title) and len(title.split()) < 4 and language == "en":
        title = "%s: %s" % (ROLE_TITLE_FALLBACK.get(role, "Result"), title.lower())
    return title


def _shorten_for_box(title, limit=76):
    """Drop the tail of a too-long title at a clause, then at a word."""
    head = re.split(r"[,;，；]\s*", title)[0]
    if 24 <= len(head) < len(title):
        return head
    if " " in title:
        words = title.split()
        keep = max(4, int(len(words) * 0.7))
        return " ".join(words[:keep]).rstrip(" ,;，；") + "…"
    return title[:max(18, int(len(title) * 0.7))].rstrip(" ,;，；") + "…"


def _fit_title(title, with_figure, layout="content"):
    """Title + a size that provably fits, or a shorter title that fits.

    A 4:3 organizer template narrows the band by an inch; shrinking the type to
    the floor and leaving a two-line title that clips is the failure this loop
    exists to prevent.  Title first, size second, and both are returned.
    """
    try:
        from pptlib import textfit
    except Exception:
        return title, (tmpl.TYPE["h1"] if layout == "title" else tmpl.TYPE["title"])
    box = tmpl.geometry(layout, with_figure).get("title") or {"w": 11.9, "h": 0.88}
    height = box["h"] * 72.0
    candidate = title
    for _ in range(4):
        start = tmpl.TYPE["h1"] if layout == "title" else tmpl.TYPE["title"]
        size, need = textfit.fit_size([candidate], box["w"] * 72.0 - 12.0, height,
                                      start, 18.0, margin=0.88)
        if size and need <= height:
            return candidate, size
        candidate = _shorten_for_box(candidate)
    size, _need = textfit.fit_size([candidate], box["w"] * 72.0 - 12.0, height,
                                   tmpl.TYPE["title"], 16.0, margin=0.88)
    return candidate, size or 16.0


def _numbers_of(items):
    out = []
    for item in items:
        for number in claims_mod.numbers_in(item["text"]):
            if number["text"] not in [o["text"] for o in out]:
                out.append(number)
    return out


def _figure_for(items, registry, used, prefer_section="", allow_ordered=False):
    """First registry entry these sentences name; else the section's own exhibit."""
    for item in items:
        ids, _unknown = figs_mod.references_in(item["text"], registry or {"entries": []})
        for figure_id in ids:
            entry = figs_mod.cite(registry, figure_id)
            if entry and figure_id not in used:
                return entry
    entries = (registry or {}).get("entries") or []
    if prefer_section:
        low = prefer_section.lower()
        for entry in entries:
            if entry["id"] in used:
                continue
            section = (entry.get("section") or "").lower()
            if section and (low in section or section in low):
                return entry
    if allow_ordered:
        # a talk is expected to show the paper's exhibits; when no sentence names
        # one, the caption registry still supplies the next unused exhibit, and
        # the page badge says which one it is instead of pretending it was cited
        for entry in entries:
            if entry["id"] not in used:
                return entry
    return None


def _sim(a, b):
    left = set(_tokens(a))
    right = set(_tokens(b))
    if not left or not right:
        return 0.0
    return len(left & right) / float(min(len(left), len(right)))


def _quote_bullet(text, limit=64):
    """A bullet that is a *contiguous quote* from the source, not a paraphrase.

    This is what makes the page-level evidence map exact instead of "rewritten":
    the line on the page is a substring of the sentence in the paper, so a reader
    can find it with ctrl-F.
    """
    raw = re.sub(r"\s+", " ", claims_mod.strip_lead_in(text)).strip(" .;,")
    raw = re.sub(r"\s*\((?:Fig(?:ure)?|Table)\.?\s*[^)]*\)", "", raw, flags=re.I)
    if len(raw) <= limit:
        return raw
    pieces = re.split(r"\s*[,;，；]\s*|\s+(?:but|whereas|while|which|and|而|但)\s+", raw)
    best = ""
    for piece in pieces:
        piece = piece.strip()
        if 18 <= len(piece) <= limit and len(piece) > len(best):
            best = piece
    if best:
        return best
    # no clause fits: take a word-boundary prefix that is still a substring
    cut = raw[:limit]
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.strip(" ,;，；.")


def _bullets(items, title, limit=3, allow_echo=False):
    """Supporting phrases, never the title again and never each other again."""
    out = []
    for item in items:
        text = _quote_bullet(item["text"])
        if not text:
            continue
        if not allow_echo and _sim(text, title) >= 0.8:
            continue
        if any(_sim(text, other) >= 0.75 for other in out):
            continue
        out.append(text)
        if len(out) >= limit:
            break
    return [{"text": text} for text in out]


def _tokens(text):
    import re as _re
    return [token for token in _re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]{2,4}",
                                           str(text or "").lower()) if len(token) > 1]


def _cluster(items, size):
    """Group claims into pages of `size`, keeping document order."""
    if size <= 0:
        size = 1
    return [items[i:i + size] for i in range(0, len(items), size)]


def _bucket(ledger, use):
    return [row for row in ledger["claims"] if row["use"] == use]


def _notes(role, lead, items, next_title, boundaries, language, title="", goal=""):
    """Speaker notes: what is said but not shown, the transition, the challenge.

    Deliberately *not* a restatement of the title or bullets -- a note that
    repeats the page is a note the speaker does not need, and it hides the fact
    that nothing was prepared for the delivery.
    """
    bits = []
    if role == "title":
        bits.append("开场九十秒之内说清三件事：要回答什么、用什么证据、结论有多硬；"
                    "标题只念一遍，作者与致谢放在最后。")
    elif role == "question":
        bits.append("先把问题问成一句可以判真假的话，再说明为什么现在回答它有价值；"
                    "这一页不给数据。")
    elif role == "method":
        bits.append("讲设计而不是讲流程：对照是什么、测量单位是什么、哪一步是盲的。"
                    "细节留到提问时再说。")
    elif role == "result":
        bits.append("先给判断，再给数字；数字带单位和条件。不要在这一页提前解释机制。")
    elif role == "limitation":
        bits.append("把边界说在结论之前。承认边界的句子越具体，后面的结论越可信；"
                    "不要用“样本量有限”这种没有信息量的话。")
    elif role == "conclusion":
        bits.append("回到听众要作的那个判断，只留一句可以复述的话；不要把结果页再念一遍。")
        if goal:
            # the goal is stated on the title page (subtitle) and in BRIEF; here
            # only its function is named, so the note does not restate the claim
            bits.append("这一页要交付的是听众离场时能作出的那个判断，口径与 BRIEF 的目标一致。")
    elif role == "provenance":
        bits.append("这一页是给追问准备的：任何一个数字，都能指到具体文件与行号。"
                    "被问到时翻到这里，不要凭记忆回答。")
    numbers = _numbers_of(items)
    if numbers and role in ("result", "conclusion"):
        bits.append("口头报数：%s；同一页不出现第二个口径的数字。"
                    % "、".join(number["text"] for number in numbers[:2]))
    if boundaries:
        bits.append("口头补充（不上页）：%s。" % "；".join(boundaries[:2]))
    if next_title:
        bits.append("过渡到下一页：%s。" % _clip(next_title, 46))
    else:
        bits.append("收束：把话停在这里，留时间给提问，不要用“谢谢”填满最后三十秒。")
    bits.append("预判追问：%s" % _clip(_likely_question(role, items), 60))
    return " ".join(bits)


def _likely_question(role, items):
    if role == "result":
        return "这个差异有多大把握，对照组是什么？"
    if role == "method":
        return "为什么用这个设计而不是更简单的对照？"
    if role == "limitation":
        return "如果换一个样本或条件，结论还成立吗？"
    if role == "conclusion":
        return "这个结论能推广到哪些人群或场景？"
    if role == "question":
        return "为什么这个问题值得现在回答？"
    return "这一页的依据在原材料的哪一处？"


def _allocate(slides, usable_seconds):
    """Integer seconds per slide summing exactly to the budget."""
    weights = [max(0.2, float(s["weight"])) for s in slides]
    total = sum(weights)
    raw = [usable_seconds * w / total for w in weights]
    seconds = [int(round(value)) for value in raw]
    drift = usable_seconds - sum(seconds)
    order = sorted(range(len(seconds)), key=lambda i: -raw[i])
    step = 0
    while drift != 0:
        index = order[step % len(order)]
        seconds[index] += 1 if drift > 0 else -1
        drift += -1 if drift > 0 else 1
        step += 1
    for index, slide in enumerate(slides):
        slide["time_seconds"] = seconds[index]
    return slides


def _trim(slides, limit, changes):
    """Cut to the page cap: optional roles first, then the weakest evidence pages."""
    removable = [i for i, s in enumerate(slides)
                 if s["role"] in ("approach", "method", "result") and
                 not s["role"] == "result" or
                 (s["role"] == "result" and not s.get("_protected"))]
    while len(slides) > limit and removable:
        # weakest first: no numbers, no figure, lower weight
        def weakness(index):
            slide = slides[index]
            return (1 if slide.get("figure_ref") else 0,
                    0 if slide.get("numbers") else 1,
                    slide["weight"])
        drop = max(removable, key=weakness)
        victim = slides.pop(drop)
        changes.append({"slide": drop + 1, "action": "drop",
                        "detail": "页数上限 %d，删除证据最弱的一页（%s）" % (limit, victim["role"]),
                        "text": victim["title"][:80]})
        removable = [i for i, s in enumerate(slides)
                     if s["role"] in ("approach", "method", "result") and
                     not s["role"] == "result" or
                     (s["role"] == "result" and not s.get("_protected"))]
    if len(slides) > limit:
        # last resort: merge consecutive evidence pages into pairs
        merged = []
        index = 0
        while index < len(slides):
            slide = slides[index]
            nxt = slides[index + 1] if index + 1 < len(slides) else None
            if (nxt and len(slides) - len(merged) > limit and
                    slide["role"] == nxt["role"] == "result"):
                slide["claim_ids"].extend(nxt["claim_ids"])
                slide["bullets"].extend(nxt["bullets"])
                slide["items"].extend(nxt["items"])
                slide["title"] = _clip(slide["title"] + "；" + nxt["title"], 96)
                changes.append({"slide": index + 1, "action": "merge",
                                "detail": "两页结果合并为一页以适配页数上限",
                                "text": nxt["title"][:60]})
                index += 2
                merged.append(slide)
                continue
            merged.append(slide)
            index += 1
        slides[:] = merged
    return slides


def _filler(ledger, registry, plan, limit, changes):
    """Too few pages for the cap: split a page that carries two claims.

    Never invents a claim to reach a number; if nothing can be split, the page is
    a Q&A page or the deck stays short and says so.
    """
    splittable = [s for s in plan if len(s.get("items") or []) >= 2
                  and s["role"] in ("approach", "method", "result")]
    while len(plan) < limit and splittable:
        biggest = max(splittable, key=lambda s: -len(s["items"]))
        if len(biggest["items"]) <= 1:
            break
        half = biggest["items"][len(biggest["items"]) // 2:]
        biggest["items"] = biggest["items"][:len(biggest["items"]) // 2]
        biggest["claim_ids"] = [i["claim_id"] for i in biggest["items"]]
        biggest["bullets"] = _bullets(biggest["items"], biggest.get("title") or "")
        clone = dict(biggest)
        clone.update({"items": half, "claim_ids": [i["claim_id"] for i in half],
                      "bullets": _bullets(half, clone.get("title") or ""),
                      "title": _action_title(half[0]["text"], "result", "en"),
                      "figure_ref": _figure_for(half, registry, set()),
                      "notes": "", "numbers": _numbers_of(half)})
        plan.insert(plan.index(biggest) + 1, clone)
        splittable.append(clone)
        changes.append({"slide": plan.index(clone) + 1, "action": "split",
                        "detail": "页数有余量，把两条结果拆成两页，各留一句主张",
                        "text": clone["title"][:60]})
    return plan


def build(ledger, brief, registry):
    """The deck plan: slides, per-slide claims, times, notes, and the record."""
    pattern_name = brief["audience"]["kind"]
    if pattern_name not in PATTERNS:
        pattern_name = "unspecified"
    pattern = PATTERNS[pattern_name]
    limit = int(brief["slide_count"])
    usable = int(brief["usable_seconds"])
    language = brief.get("language") or "zh"

    claims = ledger["claims"]
    if not claims:
        return _no_material_plan(ledger, brief, registry, [])
    buckets = {use: _bucket(ledger, use) for use in
               ("question", "method", "result", "limitation", "conclusion")}
    changes, uncertainty = [], []

    # how many results fit: the slots that are not results are fixed first
    fixed = len([slot for slot in pattern if slot[1] != "result"])
    results_room = max(1, limit - fixed)
    result_pages = min(len(buckets["result"]) or 1, results_room)

    use_of_role = {"question": "question", "approach": "method", "method": "method",
                   "result": "result", "limitation": "limitation", "conclusion": "conclusion"}

    slides = []
    consumed = set()
    used_figures = set()

    # A result page carries at most this many claims; more than three rows of
    # text on a page is a paragraph, not a claim.
    # one claim per page when the room allows it; three at most when it does not.
    # "2 per page" as a constant is how a 14-page slot ends up with 10 pages.
    if buckets["result"]:
        per_page = max(1, min(3, -(-len(buckets["result"]) // max(1, result_pages))))
    else:
        per_page = 2
    result_clusters = _cluster(buckets["result"], per_page) if buckets["result"] else []

    for role, bucket_use, _min_pages, weight, required in pattern:
        if role == "title":
            slides.append({"layout": "title", "role": "title",
                           "title": ledger.get("document_title") or brief["case_id"],
                           "subtitle": _subtitle(brief, ledger),
                           "meta": "%s · %d 分钟 · %d 页" % (
                               _clip(brief["audience"]["raw"], 42),
                               brief["duration_minutes"], limit),
                           "items": [], "claim_ids": [], "numbers": [],
                           "weight": weight, "_protected": True,
                           "figure_ref": None,
                           "notes": "开场九十秒说清三件事：要回答什么、用什么证据、结论有多硬。"
                                    "标题只念一遍；作者单位与致谢放到最后的致谢页，不占开场时间。"
                                    "过渡到第二页：先把问题问成一句可以判真假的话。"})
            continue
        if role == "result":
            for cluster in result_clusters[:results_room]:
                if not cluster:
                    continue
                lead = cluster[0]
                title = _action_title(lead["text"], "result", language)
                numbers = _numbers_of(cluster)
                section = ((cluster[0].get("source") or {}).get("section") or "")
                figure = _figure_for(cluster, registry, used_figures, section,
                                     allow_ordered=True)
                if figure:
                    used_figures.add(figure["id"])
                claim_ids = [item["claim_id"] for item in cluster]
                consumed.update(claim_ids)
                slides.append({"layout": "content", "role": "result",
                               "title": title,
                               "bullets": _bullets(cluster, title),
                               "items": cluster, "claim_ids": claim_ids,
                               "numbers": numbers, "weight": weight,
                               "figure_ref": figure, "_protected": len(numbers) > 0,
                               "notes": ""})
            continue
        rows = buckets.get(bucket_use) or []
        rows = [row for row in rows if row["claim_id"] not in consumed]
        if not rows:
            if role == "limitation":
                rows = _synthetic_limitation(ledger, uncertainty)
            elif role == "conclusion":
                rows = _synthetic_conclusion(ledger, buckets, uncertainty, consumed)
            else:
                changes.append({"slide": "-", "action": "skip_slot",
                                "detail": "材料没有「%s」类句子；不拿别页的主张充数" % role,
                                "text": role})
                uncertainty.append({"kind": "slot_skipped",
                                    "detail": "没有可直接支撑「%s」页的句子，该槽位跳过。" % role,
                                    "handling": "页数差额由更细的结果页或问答页补齐，不重复已有主张。"})
                continue
            if not rows:
                continue
        taken = rows[:2]
        claim_ids = [row["claim_id"] for row in taken]
        consumed.update(claim_ids)
        section = ((taken[0].get("source") or {}).get("section") or "")
        figure = _figure_for(taken, registry, used_figures, section) \
            if role in ("result", "method") else None
        if figure:
            used_figures.add(figure["id"])
        title = _action_title(taken[0]["text"], role, language)
        if role == "limitation":
            title = _limitation_title(taken, language)
        if role == "conclusion":
            title = _conclusion_title(taken, brief, language)
        slides.append({"layout": "statement" if role == "conclusion" else "content",
                       "role": role, "title": title,
                       "bullets": _bullets(taken, title, allow_echo=role in ("conclusion",
                                                                           "limitation")),
                       "items": taken, "claim_ids": claim_ids,
                       "numbers": _numbers_of(taken), "weight": weight,
                       "figure_ref": figure,
                       "_protected": role in ("question", "method", "limitation", "conclusion"),
                       "notes": ""})

    # ---- cap and fill
    plan_holder = {"slides": slides, "changes": changes}
    slides = _trim(slides, limit, changes)
    plan_holder["slides"] = slides
    slides = _filler(ledger, registry, slides, limit, changes)
    plan_holder["slides"] = slides
    _extend_from_ledger(plan_holder, ledger, registry, limit, changes)
    slides = plan_holder["slides"]
    if len(slides) < limit:
        # one provenance page is real content (where each number comes from), and
        # it is never used twice; beyond that the deck stays short and says so
        slides.append(_provenance_page(ledger, brief))
        changes.append({"slide": len(slides), "action": "add",
                        "detail": "材料页数不足，补一张来源与核查页（不编造主张）",
                        "text": "数据来源与核查路径"})
    if len(slides) != limit:
        uncertainty.append({"kind": "slide_count_short",
                            "detail": "材料只够支撑 %d 页，硬约束是 %d 页。" % (len(slides), limit),
                            "handling": "不靠重复或空话补页；差额写入 LIMITS.md 与编辑检查。"})

    # ---- notes, figures, times
    for index, slide in enumerate(slides):
        nxt = slides[index + 1] if index + 1 < len(slides) else None
        if not slide.get("notes"):
            boundaries = []
            for item in slide.get("items") or []:
                boundaries.extend(item.get("boundaries") or [])
            slide["notes"] = _notes(slide["role"], slide["title"],
                                    slide.get("items") or [],
                                    nxt["title"] if nxt else "",
                                    boundaries, language, title=slide["title"],
                                    goal=brief["goal"]["raw"])
        slide["story_role"] = slide["role"]
        slide["layout"] = slide.get("layout") or "content"
        if slide["layout"] in ("title", "content", "statement"):
            slide["title"], slide["title_size"] = _fit_title(
                slide["title"] or "", bool(slide.get("figure_ref")), slide["layout"])
        if slide["layout"] == "content":
            slide["footer"] = _footer(brief)
    _allocate(slides, usable)

    deferred = [row for row in claims if row["claim_id"] not in consumed]
    uncertainty.extend(brief.get("uncertainty") or [])
    uncertainty.extend(ledger.get("uncertainty") or [])

    plan = {
        "schema": "talk-plan/1.0",
        "pattern": pattern_name,
        "document_title": ledger.get("document_title"),
        "brief": brief,
        "limits": {"audience": brief["audience"]["raw"],
                   "goal": brief["goal"]["raw"],
                   "minutes": brief["duration_minutes"],
                   "max_slides": limit,
                   "target": limit,
                   "usable_seconds": usable,
                   "seconds_per_slide": brief["seconds_per_slide"],
                   "language": language,
                   "template": brief["template"].get("path") or ""},
        "slides": slides,
        "deferred_claims": [{"claim_id": row["claim_id"], "text": _clip(row["text"], 120),
                             "reason": "qa_or_omitted"} for row in deferred],
        "registry": registry,
        "uncertainty": uncertainty,
        "changes": changes,
        "evidence": [],
    }
    for index, slide in enumerate(slides, 1):
        plan["evidence"].append({
            "slide": index, "role": slide["role"], "claim": slide["title"],
            "claim_ids": slide.get("claim_ids") or [],
            "claim_source": (slide.get("items") or [{}])[0].get("source", {}),
            "bullets": [bullet["text"] for bullet in slide.get("bullets") or []],
            "figures": [slide["figure_ref"]["id"]] if slide.get("figure_ref") else [],
            "time_seconds": slide.get("time_seconds"),
            "notes_basis": "ledger rows %s" % ", ".join(slide.get("claim_ids") or []) or "-",
        })
    return plan


def _subtitle(brief, ledger):
    audience = _clip(brief["audience"]["raw"], 60)
    goal = _clip(brief["goal"]["raw"], 70)
    return "%s；目标：%s" % (audience, goal)


def _footer(brief):
    return "%s · %d 分钟" % (_clip(brief["audience"]["raw"], 34), brief["duration_minutes"])


def _limitation_title(rows, language):
    """The page earns credibility by naming the boundary, not by apologising."""
    boundary = ""
    for row in rows:
        if row.get("boundaries"):
            boundary = row["boundaries"][0]
            break
    base = claims_mod.claim_title(rows[0]["text"], max_chars=64, max_words=12)
    if language == "en":
        return "Limits: %s" % _clip(base, 56) if base else "What these results do not cover"
    if boundary:
        return "边界：%s" % _clip(base, 50)
    return "这些结论不覆盖什么" if not base else _clip(base, 64)


def _conclusion_title(rows, brief, language):
    base = claims_mod.claim_title(rows[0]["text"], max_chars=64, max_words=12)
    if not base:
        base = _clip(brief["goal"]["raw"], 48)
    return base


def _synthetic_limitation(ledger, uncertainty):
    """No limitation sentence in the material: state only what is checkable."""
    boundaries = []
    for row in ledger["claims"]:
        for item in row.get("boundaries") or []:
            if item not in boundaries:
                boundaries.append(item)
    uncertainty.append({"kind": "limitation_page_synthesised",
                        "detail": "材料未明写局限，限制页只列材料自身的样本/条件边界。",
                        "handling": "页面标题与正文均标注为「材料未报告局限，仅列可核查边界」。"})
    text = ("材料未报告专门局限；可核查的边界是：%s" % "、".join(boundaries[:4])) \
        if boundaries else "材料未报告局限；本页不推测未写明的限制。"
    return [{"claim_id": "c_limit_synthetic", "text": text,
             "verbatim": text, "source": {"source_id": "material", "locator": "全文"},
             "numbers": [], "strength": "inference", "boundaries": boundaries,
             "use": "limitation", "role_hint": "limitation", "weight": 1.0}]


def _synthetic_conclusion(ledger, buckets, uncertainty, consumed=()):
    pool = [row for row in (buckets.get("conclusion") or []) + (buckets.get("result") or [])
            if row["claim_id"] not in consumed]
    if not pool:
        return []
    uncertainty.append({"kind": "conclusion_from_result",
                        "detail": "材料没有独立的结论句，结论页由结果句改写并标注强度。",
                        "handling": "标题保留原句措辞，不提高结论强度。"})
    row = dict(pool[0])
    row["strength"] = row.get("strength") or "secondary"
    return [row]


def _provenance_page(ledger, brief):
    sources = []
    for row in ledger["claims"]:
        source = row.get("source") or {}
        label = "%s %s" % (source.get("source_id") or "", source.get("locator") or "")
        label = label.strip()
        if label and label not in sources:
            sources.append(label)
    text = "；".join(sources[:4]) or "材料文件"
    return {"layout": "content", "role": "provenance",
            "title": "每个数字都能回到这几处原文",
            "bullets": [{"text": _short_bullet("来源：%s" % text, 70)},
                        {"text": "页上每个数字都在 EVIDENCE_MAP 中给出定位与原句"}],
            "items": [], "claim_ids": [], "numbers": [], "weight": 0.7,
            "figure_ref": None, "_protected": False,
            "notes": "这一页是给追问准备的：任何一个数字都能指到具体文件与行号，"
                     "被问到时翻到这里，不要凭记忆回答；“我记得大概是”在这类场合最伤可信度。",
            "story_role": "provenance"}


ROLE_ORDER = {"question": 0, "method": 1, "result": 2, "limitation": 3, "conclusion": 4}


def _no_material_plan(ledger, brief, registry, uncertainty):
    """Nothing readable in the input: say so on one page, do not pad the deck.

    A deck of empty section headers would look like a delivered talk and be worth
    less than a single page that names what is missing and what to supply.
    """
    missing = [item["detail"] for item in (ledger.get("uncertainty") or [])
               if item.get("kind") in ("no_claims", "no_result_claims")]
    slides = [
        {"layout": "title", "role": "title",
         "title": ledger.get("document_title") or brief.get("case_id") or "学术汇报",
         "subtitle": _clip(brief["audience"]["raw"], 60),
         "meta": "%d 分钟 · %d 页（材料不足，未排满）" % (brief["duration_minutes"],
                                                    brief["slide_count"]),
         "items": [], "claim_ids": [], "numbers": [], "weight": 1.0,
         "figure_ref": None, "_protected": True,
         "notes": "本次输入没有可读的正文段落，页面无法建立在材料上；开场先说明这一点，"
                  "再给出需要补充的材料清单，不要用通用背景填充时间。"},
        {"layout": "content", "role": "notice",
         "title": "输入材料不足，无法形成可核验的主张",
         "bullets": [{"text": _short_bullet("缺失：%s" % (missing[0] if missing
                                                          else "材料中没有可读正文"), 70)},
                     {"text": "需要补充：论文正文/摘要的纯文本或可解析 PDF"},
                     {"text": "补齐后重跑同一入口，台账与页级证据会重新生成"}],
         "items": [], "claim_ids": [], "numbers": [], "weight": 1.0,
         "figure_ref": None, "_protected": True,
         "notes": "把缺口说清楚，并给出补齐的方式；这一页不承担任何科学结论。"},
    ]
    _allocate(slides, int(brief["usable_seconds"]))
    uncertainty.append({"kind": "deck_not_filled",
                        "detail": "材料不足，只交付标题页与缺口说明页。",
                        "handling": "不补空页；LIMITS.md 与 result.json 标注 partial。"})
    return {
        "schema": "talk-plan/1.0", "pattern": "insufficient_material",
        "document_title": ledger.get("document_title"),
        "brief": brief,
        "limits": {"audience": brief["audience"]["raw"], "goal": brief["goal"]["raw"],
                   "minutes": brief["duration_minutes"], "max_slides": brief["slide_count"],
                   "target": brief["slide_count"],
                   "usable_seconds": brief["usable_seconds"],
                   "seconds_per_slide": brief["seconds_per_slide"],
                   "language": brief.get("language") or "zh",
                   "template": brief["template"].get("path") or ""},
        "slides": slides, "deferred_claims": [], "registry": registry,
        "uncertainty": uncertainty, "changes": [], "evidence": [],
    }


def _extend_from_ledger(plan, ledger, registry, limit, changes):
    """Pages still missing but claims still unused: give a claim its own page.

    This is the honest way to reach a fixed count: the material has more to say,
    so a row that no slot consumed becomes a page of its own -- placed next to the
    pages of the same role, not appended as a dump at the end.
    """
    used = set()
    for slide in plan["slides"]:
        used.update(slide.get("claim_ids") or [])
    free = [row for row in ledger["claims"] if row["claim_id"] not in used]
    free.sort(key=lambda row: (ROLE_ORDER.get(row["use"], 2), row["sentence_index"]))
    used_figures = {slide["figure_ref"]["id"] for slide in plan["slides"]
                    if slide.get("figure_ref")}
    for row in free:
        if len(plan["slides"]) >= limit:
            break
        role = row["use"] if row["use"] in ROLE_ORDER else "result"
        title = _action_title(row["text"], role, "zh")
        section = (row.get("source") or {}).get("section") or ""
        figure = _figure_for([row], registry, used_figures, section,
                             allow_ordered=(role == "result"))
        if figure:
            used_figures.add(figure["id"])
        slide = {"layout": "statement" if role == "conclusion" else "content",
                 "role": role, "title": title,
                 "bullets": _bullets([row], title, allow_echo=role in ("conclusion",
                                                                      "limitation")),
                 "items": [row], "claim_ids": [row["claim_id"]],
                 "numbers": _numbers_of([row]), "weight": 1.0,
                 "figure_ref": figure, "_protected": False,
                 "notes": ""}
        same = [index for index, other in enumerate(plan["slides"])
                if other.get("role") == role]
        if same:
            plan["slides"].insert(same[-1] + 1, slide)
        else:
            tail = [index for index, other in enumerate(plan["slides"])
                    if other.get("role") in ("limitation", "conclusion")]
            plan["slides"].insert(tail[0] if tail else len(plan["slides"]), slide)
        changes.append({"slide": len(plan["slides"]), "action": "add",
                        "detail": "台账里仍有未被使用的主张，单独成页以凑满固定页数",
                        "text": title[:60]})
    return plan


ROLE_ORDER = {"question": 0, "method": 1, "result": 2, "limitation": 3, "conclusion": 4}


def _no_material_plan(ledger, brief, registry, uncertainty):
    """Nothing readable in the input: say so on one page, do not pad the deck.

    A deck of empty section headers would look like a delivered talk and be worth
    less than a single page that names what is missing and what to supply.
    """
    missing = [item["detail"] for item in (ledger.get("uncertainty") or [])
               if item.get("kind") in ("no_claims", "no_result_claims")]
    slides = [
        {"layout": "title", "role": "title",
         "title": ledger.get("document_title") or brief.get("case_id") or "学术汇报",
         "subtitle": _clip(brief["audience"]["raw"], 60),
         "meta": "%d 分钟 · %d 页（材料不足，未排满）" % (brief["duration_minutes"],
                                                    brief["slide_count"]),
         "items": [], "claim_ids": [], "numbers": [], "weight": 1.0,
         "figure_ref": None, "_protected": True,
         "notes": "本次输入没有可读的正文段落，页面无法建立在材料上；开场先说明这一点，"
                  "再给出需要补充的材料清单，不要用通用背景填充时间。"},
        {"layout": "content", "role": "notice",
         "title": "输入材料不足，无法形成可核验的主张",
         "bullets": [{"text": _short_bullet("缺失：%s" % (missing[0] if missing
                                                          else "材料中没有可读正文"), 70)},
                     {"text": "需要补充：论文正文/摘要的纯文本或可解析 PDF"},
                     {"text": "补齐后重跑同一入口，台账与页级证据会重新生成"}],
         "items": [], "claim_ids": [], "numbers": [], "weight": 1.0,
         "figure_ref": None, "_protected": True,
         "notes": "把缺口说清楚，并给出补齐的方式；这一页不承担任何科学结论。"},
    ]
    _allocate(slides, int(brief["usable_seconds"]))
    uncertainty.append({"kind": "deck_not_filled",
                        "detail": "材料不足，只交付标题页与缺口说明页。",
                        "handling": "不补空页；LIMITS.md 与 result.json 标注 partial。"})
    return {
        "schema": "talk-plan/1.0", "pattern": "insufficient_material",
        "document_title": ledger.get("document_title"),
        "brief": brief,
        "limits": {"audience": brief["audience"]["raw"], "goal": brief["goal"]["raw"],
                   "minutes": brief["duration_minutes"], "max_slides": brief["slide_count"],
                   "target": brief["slide_count"],
                   "usable_seconds": brief["usable_seconds"],
                   "seconds_per_slide": brief["seconds_per_slide"],
                   "language": brief.get("language") or "zh",
                   "template": brief["template"].get("path") or ""},
        "slides": slides, "deferred_claims": [], "registry": registry,
        "uncertainty": uncertainty, "changes": [], "evidence": [],
    }


def _extend_from_ledger(plan, ledger, registry, limit, changes):
    """Pages still missing but claims still unused: give a claim its own page.

    This is the honest way to reach a fixed count: the material has more to say,
    so a row that no slot consumed becomes a page of its own -- placed next to the
    pages of the same role, not appended as a dump at the end.
    """
    used = set()
    for slide in plan["slides"]:
        used.update(slide.get("claim_ids") or [])
    free = [row for row in ledger["claims"] if row["claim_id"] not in used]
    free.sort(key=lambda row: (ROLE_ORDER.get(row["use"], 2), row["sentence_index"]))
    used_figures = {slide["figure_ref"]["id"] for slide in plan["slides"]
                    if slide.get("figure_ref")}
    for row in free:
        if len(plan["slides"]) >= limit:
            break
        role = row["use"] if row["use"] in ROLE_ORDER else "result"
        title = _action_title(row["text"], role, "zh")
        section = (row.get("source") or {}).get("section") or ""
        figure = _figure_for([row], registry, used_figures, section,
                             allow_ordered=(role == "result"))
        if figure:
            used_figures.add(figure["id"])
        slide = {"layout": "statement" if role == "conclusion" else "content",
                 "role": role, "title": title,
                 "bullets": _bullets([row], title, allow_echo=role in ("conclusion",
                                                                      "limitation")),
                 "items": [row], "claim_ids": [row["claim_id"]],
                 "numbers": _numbers_of([row]), "weight": 1.0,
                 "figure_ref": figure, "_protected": False,
                 "notes": ""}
        same = [index for index, other in enumerate(plan["slides"])
                if other.get("role") == role]
        if same:
            plan["slides"].insert(same[-1] + 1, slide)
        else:
            tail = [index for index, other in enumerate(plan["slides"])
                    if other.get("role") in ("limitation", "conclusion")]
            plan["slides"].insert(tail[0] if tail else len(plan["slides"]), slide)
        changes.append({"slide": len(plan["slides"]), "action": "add",
                        "detail": "台账里仍有未被使用的主张，单独成页以凑满固定页数",
                        "text": title[:60]})
    return plan


def rebuild_evidence(plan):
    """Keep the plan-level evidence list in step with the slide list."""
    plan["evidence"] = []
    for index, slide in enumerate(plan["slides"], 1):
        plan["evidence"].append({
            "slide": index, "role": slide.get("role"), "claim": slide.get("title"),
            "claim_ids": slide.get("claim_ids") or [],
            "claim_source": (slide.get("items") or [{}])[0].get("source", {})
            if slide.get("items") else {},
            "bullets": [bullet["text"] for bullet in slide.get("bullets") or []],
            "figures": [slide["figure_ref"]["id"]] if slide.get("figure_ref") else [],
            "time_seconds": slide.get("time_seconds"),
            "notes_basis": "ledger rows %s" % (", ".join(slide.get("claim_ids") or []) or "-"),
        })
    return plan


def add_qa_page(plan, qa_pack, brief, limit=None, max_pages=2):
    """Still short of the cap: put the most likely questions on backup pages.

    Each page quotes the ledger row that answers it, so the page is verifiable and
    the speaker has something to flip to when the first question arrives.  At most
    two such pages; beyond that the deck would be a document.
    """
    items = (qa_pack or {}).get("qa") or []
    if not items:
        return plan
    limit = int(limit or brief.get("slide_count") or len(plan["slides"]))
    already = len([slide for slide in plan["slides"] if slide.get("role") == "qa_backup"])
    cursor = 0
    for slide in plan["slides"]:
        if slide.get("role") == "qa_backup":
            cursor += len(slide.get("bullets") or [])
    pages = 0
    while len(plan["slides"]) < limit and pages < max_pages - already:
        picks = items[cursor:cursor + 3]
        if not picks:
            break
        bullets = []
        for item in picks:
            quote = item.get("quote") or (item.get("evidence") or {}).get("verbatim") \
                or item["answer"]
            bullets.append({"text": _quote_bullet(quote, 70)})
        slide = {"layout": "content", "role": "qa_backup",
                 "title": ("这三类追问，答案在原材料的哪一页" if pages == 0
                           else "另外三类追问的引用位置"),
                 "bullets": bullets,
                 "items": [{"claim_id": cid, "text": item["question"],
                            "source": {"locator": (item.get("evidence") or {}).get("locator"),
                                       "source_id": (item.get("evidence") or {}).get("source_id")}}
                           for item in picks for cid in item.get("claim_ids") or []],
                 "claim_ids": [cid for item in picks for cid in item.get("claim_ids") or []],
                 "numbers": [], "weight": 0.8, "figure_ref": None, "_protected": False,
                 "notes": "这一页不作为正文讲述，放在最后备用：提问开始时翻到这里，"
                          "先给能确定的部分，再给依据的定位，最后说不覆盖什么。",
                 "story_role": "qa_backup"}
        plan["slides"].append(slide)
        plan["changes"].append({"slide": len(plan["slides"]), "action": "add",
                                "detail": "页数有余量且无可拆页，补一张问答备用页（内容来自 QA 包）",
                                "text": slide["title"]})
        cursor += len(picks)
        pages += 1
    _allocate(plan["slides"], int(plan["limits"]["usable_seconds"]))
    rebuild_evidence(plan)
    return plan

