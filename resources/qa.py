"""The Q&A pack: the questions this talk invites, answered from the ledger only.

A talk without a Q&A pack is a talk whose author is improvising under pressure,
and improvising is how a careful "associated with" becomes "caused" in front of a
reviewer.  So each answer is assembled from three parts that already exist:

1. what the material can claim (a ledger row, quoted);
2. where it says so (file + page/line);
3. what it does not cover (the boundary that row already carries).

The two hostile questions -- the confound and the generalisation -- are not
optional.  If the material cannot answer one of them, the answer says so, which
is a stronger position than inventing a post-hoc analysis.
"""

import re

import claims as claims_mod

TYPES = ("confound", "generalisation", "statistics", "method", "baseline", "novelty",
         "measurement")

QUESTION_TEXT = {
    "confound": ("这个差异有没有可能是别的原因造成的，比如批次、条件或选择偏倚？",
                 "What else could explain this difference -- batch, conditions, selection?"),
    "generalisation": ("这个结论能推广到其他样本、人群或场景吗？",
                       "Does this generalise beyond the samples studied?"),
    "statistics": ("样本量是多少，这个差异在统计上站得住吗？",
                   "What is n, and does the difference survive statistics?"),
    "method": ("为什么用这个设计，而不是更简单的对照？",
               "Why this design rather than a simpler control?"),
    "baseline": ("和什么比？对照组的基线是否可比？",
                 "Compared with what, and is the baseline comparable?"),
    "novelty": ("和已有工作相比，新在哪里？",
                "What is new relative to prior work?"),
    "measurement": ("这个指标是怎么测的，测量误差有多大？",
                    "How was this measured, and how large is the measurement error?"),
}

TYPE_OF_USE = {"question": ("baseline", "novelty"),
               "method": ("method", "measurement"),
               "result": ("statistics", "confound", "baseline"),
               "limitation": ("generalisation", "confound"),
               "conclusion": ("novelty", "generalisation")}

HEDGE = {"primary": "这是材料中的主要结果", "secondary": "这是材料中的倾向性表述",
         "preliminary": "材料自己标注为初步结果", "prior_work": "这是材料转述的既有工作",
         "inference": "这是材料中的推论，不是直接测量"}

CAUSAL = ("cause", "caused", "because", "drives", "leads to", "results in", "due to",
          "导致", "引起", "因为", "驱动", "造成")


def _clip(text, limit):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit].rstrip(" ,;，；") + "…"


def _locator(row):
    source = row.get("source") or {}
    bits = [source.get("source_id") or "", source.get("locator") or ""]
    obj = source.get("object") or ""
    if obj and obj not in bits:
        bits.append(obj)
    return " ".join(bit for bit in bits if bit).strip() or "材料"


def _boundary(row, ledger):
    own = row.get("boundaries") or []
    if own:
        return "、".join(own[:3])
    if row.get("use") == "limitation":
        return _clip(row["text"], 90)
    return ""


def _answer(row, language, ledger, extra_boundary=""):
    """Claim, locator, boundary -- in that order, and nothing else."""
    text = _clip(row["text"], 150)
    locator = _locator(row)
    boundary = _boundary(row, ledger) or extra_boundary
    strength = HEDGE.get(row.get("strength") or "", "")
    if language == "en":
        parts = ["What the material supports: %s (%s; %s)." % (text, locator, strength)]
        parts.append("What it does not cover: %s." % (
            boundary or "the source does not state a limit for this claim"))
        return " ".join(parts)
    parts = ["能确定的是：%s（%s；%s）。" % (text, locator, strength)]
    parts.append("不覆盖：%s。" % (boundary or "材料没有为这条主张写边界"))
    return " ".join(parts)


def _candidates(ledger):
    """Every (type, row) pair the material can actually answer, best row first."""
    out = []
    for row in ledger["claims"]:
        uses = TYPE_OF_USE.get(row.get("use") or "result", ("statistics",))
        low = (row.get("verbatim") or "").lower()
        for kind in uses:
            weight = 1.0
            if kind == "confound" and any(cue in low for cue in CAUSAL):
                weight += 1.5
            if kind == "statistics" and claims_mod.numbers_in(row["text"]):
                weight += 1.2
            if kind == "generalisation" and row.get("boundaries"):
                weight += 1.0
            if kind == "method" and row.get("use") == "method":
                weight += 1.0
            if kind == "novelty" and row.get("use") == "conclusion":
                weight += 0.8
            out.append({"type": kind, "row": row, "weight": weight})
    out.sort(key=lambda item: -item["weight"])
    return out


def build(ledger, plan, brief, minimum=5, maximum=8):
    language = brief.get("language") or "zh"
    claim_to_slide = {}
    for index, slide in enumerate(plan["slides"], 1):
        for claim_id in slide.get("claim_ids") or []:
            claim_to_slide.setdefault(claim_id, index)

    items, used_claims = [], set()
    candidates = _candidates(ledger)
    # the two hostile questions first, so they cannot be crowded out later
    priority = ["confound", "generalisation", "statistics", "method", "baseline",
                "measurement", "novelty"]
    for kind in priority:
        if len(items) >= maximum:
            break
        pool = [cand for cand in candidates if cand["type"] == kind and
                cand["row"]["claim_id"] not in used_claims]
        if not pool:
            continue
        # in a fixed-count deck an unused claim is answered from its own row
        pick = pool[0]
        row = pick["row"]
        used_claims.add(row["claim_id"])
        question = QUESTION_TEXT[kind][0 if language == "zh" else 1]
        items.append({
            "qa_id": "q%d" % (len(items) + 1),
            "type": kind,
            "question": question,
            "answer": _answer(row, language, ledger),
            "claim_ids": [row["claim_id"]],
            "evidence": {"source_id": (row.get("source") or {}).get("source_id"),
                         "locator": (row.get("source") or {}).get("locator"),
                         "verbatim": _clip(row.get("verbatim") or row["text"], 220)},
            "strength": row.get("strength"),
            "quote": row.get("verbatim") or row["text"],
            "uncertainty": _boundary(row, ledger) or "材料未给出该问题的直接依据",
            "backup_slide": claim_to_slide.get(row["claim_id"], 0),
        })
        if len(items) >= minimum and kind not in ("confound", "generalisation"):
            # keep filling until the minimum, but never skip the hostile pair
            continue

    # a pack below the minimum gets the remaining strongest rows, still cited
    for cand in candidates:
        if len(items) >= minimum:
            break
        row = cand["row"]
        if row["claim_id"] in used_claims:
            continue
        used_claims.add(row["claim_id"])
        kind = cand["type"]
        items.append({
            "qa_id": "q%d" % (len(items) + 1),
            "type": kind,
            "question": QUESTION_TEXT[kind][0 if language == "zh" else 1],
            "answer": _answer(row, language, ledger),
            "claim_ids": [row["claim_id"]],
            "evidence": {"source_id": (row.get("source") or {}).get("source_id"),
                         "locator": (row.get("source") or {}).get("locator"),
                         "verbatim": _clip(row.get("verbatim") or row["text"], 220)},
            "strength": row.get("strength"),
            "quote": row.get("verbatim") or row["text"],
            "uncertainty": _boundary(row, ledger) or "材料未给出该问题的直接依据",
            "backup_slide": claim_to_slide.get(row["claim_id"], 0),
        })

    missing = [kind for kind in ("confound", "generalisation")
               if kind not in {item["type"] for item in items}]
    uncertainty = []
    if missing:
        uncertainty.append({"kind": "qa_gap",
                            "detail": "材料不足以回答：%s" % "、".join(missing),
                            "handling": "对应问题在 QA.md 中标为「材料未支持」，回答只说不能确定什么。"})
    if len(items) < minimum:
        uncertainty.append({"kind": "qa_short",
                            "detail": "只组出 %d 个有依据的问题，少于 %d 个。" % (len(items), minimum),
                            "handling": "不补编问题；差额写入 LIMITS.md。"})

    return {"qa": items, "count": len(items), "missing_types": missing,
            "uncertainty": uncertainty,
            "rule": "答案只由台账行拼成：能确定什么 / 依据在哪 / 不覆盖什么"}
