"""The evidence ledger: every sentence that could go on a page, with its locator.

A slide claim is only allowed to exist if a ledger row exists for it, and a row
is only allowed to exist if the source says it in words we can quote.  That is
what makes "the audience asked where this number comes from" answerable: the row
carries the file, the page or line range, the verbatim sentence, the numbers with
their units, the evidence strength and the boundary that sentence already states.

Nothing here paraphrases.  `text` is the source sentence, trimmed of its reporting
clause only when a title needs it, and `verbatim` keeps the original.
"""

import re

import claims as claims_mod

# Strength of the claim as the material states it -- not as we would like it.
PRIMARY_CUES = ("we found", "we show", "we observed", "we measured", "we report",
                "was reduced", "were reduced", "increased", "decreased", "was higher",
                "was lower", "significant", "p =", "p<", "p <", "p=",
                "我们发现", "结果表明", "研究结果显示", "显著", "降低了", "提高了", "增加了")
WEAK_CUES = ("may", "might", "could", "suggest", "suggests", "appears", "likely",
             "preliminary", "trend", "possible", "potential", "hypothes",
             "可能", "提示", "初步", "有望", "或许", "倾向于")
PRIOR_CUES = ("previous stud", "prior work", "earlier work", "has been reported",
              "it is known", "reported by", "文献", "已有研究", "此前研究", "据报道")
INFER_CUES = ("therefore", "thus", "these results suggest", "taken together",
              "we conclude", "in conclusion", "因此", "综上", "由此可见", "我们认为")

BOUNDARY_CUES = ("n =", "n=", "n = ", "in vitro", "in vivo", "one cell line", "single cell",
                 "small sample", "only", "limited to", "at a single", "cross-sectional",
                 "retrospective", "preclinical", "mouse", "mice", "体外", "单一", "仅",
                 "小样本", "回顾性", "临床前")

USE_OF_ROLE = {"question": "question", "approach": "method", "method": "method",
               "result": "result", "comparison": "result", "mechanism": "result",
               "limitation": "limitation", "conclusion": "conclusion"}

SECTION_PRIORITY = (("result", 5), ("finding", 5), ("discussion", 4), ("conclusion", 4),
                    ("method", 4), ("experiment", 3), ("intro", 2), ("background", 2),
                    ("abstract", 1))

STOP = set("""a an the of and or to in on for with by as at from is are was were be been
this that these those it its we our they their than then so such not no can may might
与 和 的 了 是 在 这 那 我 我们 他 它 及 或 等 中 为 对 从 到 有 无 可以 可能""".split())


def _tokens(text):
    import re as _re
    return [token for token in _re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]{2,4}",
                                           str(text or "").lower())
            if token not in STOP and len(token) > 1]


def _section_priority(section):
    low = (section or "").lower()
    for key, priority in SECTION_PRIORITY:
        if key in low:
            return priority
    return 2


def _dedupe(rows):
    """One row per claim: the abstract and the results say it twice.

    Keeping both is how a talk loses a page to repetition ("2.4 fold" on the
    summary page and again on the results page).  The copy from the section that
    carries the evidence wins; ties break by document order, so the survivor is
    the one a reader would cite.
    """
    ordered = sorted(rows, key=lambda row: (-_section_priority(
        (row.get("source") or {}).get("section")), row["sentence_index"]))
    kept, dropped = [], []
    for row in ordered:
        bag = set(_tokens(claims_mod.strip_lead_in(row["text"])))
        twin = None
        mine = {(number["value"], number.get("unit") or "")
                for number in row.get("numbers") or []}
        for other in kept:
            theirs = {(number["value"], number.get("unit") or "")
                      for number in other.get("numbers") or []}
            if row.get("use") == "result" and other.get("use") == "result" \
                    and mine & theirs:
                twin = (other, 1.0)
                break
            other_bag = set(_tokens(claims_mod.strip_lead_in(other["text"])))
            if not bag or not other_bag:
                continue
            overlap = len(bag & other_bag) / float(len(bag | other_bag))
            if overlap >= 0.62:
                twin = (other, overlap)
                break
        if twin:
            dropped.append({"text": row["text"][:120], "reason": "duplicate_of",
                            "locator": row["source"].get("locator"),
                            "kept": twin[0]["text"][:80], "overlap": round(twin[1], 2)})
            continue
        kept.append(row)
    kept.sort(key=lambda row: row["sentence_index"])
    return kept, dropped


def _strength(sentence, role):
    low = (sentence or "").lower()
    if any(cue in low for cue in PRIOR_CUES):
        return "prior_work"
    if any(cue in low for cue in INFER_CUES):
        return "inference"
    if any(cue in low for cue in WEAK_CUES):
        return "preliminary" if "prelim" in low or "初步" in low else "secondary"
    if any(cue in low for cue in PRIMARY_CUES):
        return "primary"
    if role == "result" and claims_mod.numbers_in(sentence):
        return "primary"
    return "secondary"


def _boundaries(sentence):
    low = (sentence or "").lower()
    hits = [cue.strip() for cue in BOUNDARY_CUES if cue in low]
    # keep the boundary phrase short and quotable
    out = []
    for hit in hits:
        if hit and hit not in out:
            out.append(hit)
    return out


def _object_of(sentence, block, registry):
    """What on the page the claim points at: a figure, a table or a paragraph."""
    text = sentence or ""
    if registry:
        ids, _unknown = _refs(text, registry)
        if ids:
            return ids[0], "figure"
    section = (block.get("section") or "").strip()
    if section:
        return section, "section"
    return block.get("locator") or "material", "paragraph"


def _refs(text, registry):
    try:
        import figs as figs_mod
        return figs_mod.references_in(text, registry)
    except Exception:
        return [], []


def build(scan, brief, registry=None):
    """One row per usable sentence, in document order, ids stable."""
    rows, skipped = [], []
    headings = [b.get("text") for b in scan.get("blocks") or [] if b.get("kind") == "heading"]
    for block in scan.get("blocks") or []:
        if block.get("kind") == "heading":
            continue
        text = (block.get("text") or "").strip()
        if not text:
            continue
        # A figure caption is an exhibit's label, not a claim: it goes to the
        # registry.  A caption pasted in as a bullet is how a legend ends up
        # masquerading as a finding.
        try:
            import figs as figs_mod
            if figs_mod.CAPTION.match(text) and len(text) < 900:
                skipped.append({"text": text[:120], "reason": "caption",
                                "locator": block.get("locator")})
                continue
        except Exception:
            pass
        for sentence in claims_mod.sentences(text):
            if len(sentence) < 20 or claims_mod.is_signpost(sentence):
                skipped.append({"text": sentence[:120], "reason": "signpost_or_short",
                                "locator": block.get("locator")})
                continue
            role, weight = claims_mod.primary_role(sentence)
            if not role:
                skipped.append({"text": sentence[:120], "reason": "no_role",
                                "locator": block.get("locator")})
                continue
            obj, obj_kind = _object_of(sentence, block, registry or {})
            rows.append({
                "claim_id": "",
                "text": claims_mod.strip_lead_in(sentence),
                "verbatim": sentence[:400],
                "source": {"source_id": block.get("path") or "",
                           "page": block.get("page"),
                           "locator": block.get("locator") or "",
                           "object": obj, "object_kind": obj_kind,
                           "section": block.get("section") or ""},
                "numbers": claims_mod.numbers_in(sentence),
                "strength": _strength(sentence, role),
                "boundaries": _boundaries(sentence),
                "use": USE_OF_ROLE.get(role, "result"),
                "role_hint": role,
                "weight": round(weight, 2),
                "sentence_index": len(rows),
            })
    for index, row in enumerate(rows, 1):
        row["claim_id"] = "c%d" % index

    rows, duplicates = _dedupe(rows)
    for index, row in enumerate(rows, 1):
        row["claim_id"] = "c%d" % index
    skipped.extend(duplicates)

    by_use = {}
    by_strength = {}
    for row in rows:
        by_use[row["use"]] = by_use.get(row["use"], 0) + 1
        by_strength[row["strength"]] = by_strength.get(row["strength"], 0) + 1

    uncertainty = []
    if not rows:
        uncertainty.append({"kind": "no_claims",
                            "detail": "材料中没有可判定角色的完整句子，页面只能放骨架。",
                            "handling": "标题页仍生成，其余页留待补材料；LIMITS.md 记录。"})
    if not any(row["use"] == "result" for row in rows):
        uncertainty.append({"kind": "no_result_claims",
                            "detail": "材料中未识别出结果类主张。",
                            "handling": "结果页改用可引用的方法或结论句，并标注证据强度。"})
    if not any(row["use"] == "limitation" for row in rows):
        uncertainty.append({"kind": "no_limitation_claims",
                            "detail": "材料没有明写局限。",
                            "handling": "限制页只写材料支持的弱项（样本、条件、外推），不编造。"})

    return {
        "claims": rows,
        "skipped": skipped[:40],
        "document_title": _document_title(scan, headings, rows),
        "section_count": len(headings),
        "stats": {"claims": len(rows), "by_use": by_use, "by_strength": by_strength,
                  "skipped": len(skipped)},
        "uncertainty": uncertainty,
        "registry": registry or {},
        "brief_slide_count": brief.get("slide_count"),
    }


def _document_title(scan, headings, rows):
    for heading in headings:
        if heading and 6 <= len(heading) <= 140:
            return heading.strip()
    if rows:
        return claims_mod.claim_title(rows[0]["text"], max_chars=90, max_words=18)
    return scan.get("case_id") or "学术汇报"


def limits_of(ledger, limit=8):
    """Boundaries the material states, deduped, for the limitation page."""
    found = []
    for row in ledger["claims"]:
        for item in row.get("boundaries") or []:
            if item not in found:
                found.append(item)
        if row.get("use") == "limitation" and row["text"] not in found:
            found.append(row["text"])
    return found[:limit]


def numbers_index(ledger):
    """value -> [(claim_id, unit, text)], for the 'key number appears once' check."""
    index = {}
    for row in ledger["claims"]:
        for number in row.get("numbers") or []:
            index.setdefault(number["value"], []).append(
                {"claim_id": row["claim_id"], "unit": number.get("unit") or "",
                 "text": number.get("text") or ""})
    return index
