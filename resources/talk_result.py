"""result.json: the contract's fields, filled from what actually happened.

The rule for the contract fields is: never drop a key the case declared, never
invent a status.  A key that asks for a deck gets the deck path, one that asks for
evidence gets the evidence map, one that asks for status gets the status this run
earned -- which is `partial` when the render never happened, even if every other
artifact exists.  Keys we cannot map are kept with a pointer and a note rather
than silently dropped, so a reviewer can see the miss.
"""

import json
import os

ARTIFACT_FILES = {
    "deck": "talk.pptx",
    "plan": "SLIDE_PLAN.json",
    "storyboard": "STORYBOARD.md",
    "ledger": "LEDGER.json",
    "ledger_md": "LEDGER.md",
    "evidence": "EVIDENCE_MAP.json",
    "evidence_md": "EVIDENCE_MAP.md",
    "notes": "SPEAKER_NOTES.md",
    "qa": "QA.json",
    "qa_md": "QA.md",
    "timeline": "TIMELINE.md",
    "brief": "BRIEF.md",
    "editorial": "EDITORIAL_CHECK.json",
    "changes": "CHANGES.md",
    "report": "REPORT.md",
    "limits": "LIMITS.md",
    "versions": "VERSIONS.json",
    "checks": "CHECKS.json",
    "sources": "SOURCE_MAP.json",
}

# substring -> artifact key, ordered: the first match wins
KEY_RULES = (
    (("status",), None),
    (("slide", "deck", "presentation", "ppt", "file"), "deck"),
    (("storyboard",), "storyboard"),
    (("outline", "structure", "page_plan", "slide_plan", "plan"), "plan"),
    (("qa", "question", "follow"), "qa"),
    (("note", "script", "speaker"), "notes"),
    (("timeline", "schedule", "run_of_show", "time"), "timeline"),
    (("brief", "audience", "goal"), "brief"),
    (("evidence", "citation", "source_map", "mapping", "attribution"), "evidence"),
    (("ledger", "claims", "claim"), "ledger"),
    (("editorial", "audit", "quality", "check"), "editorial"),
    (("change", "edit_log"), "changes"),
    (("version", "history"), "versions"),
    (("render", "export", "preview", "pdf", "png"), "deck"),
    (("uncertain", "limit", "caveat", "risk"), "limits"),
    (("report", "readme", "summary"), "report"),
)


def _resolve(key, artifacts, preview):
    low = key.lower()
    for tokens, target in KEY_RULES:
        if any(token in low for token in tokens):
            if target is None:
                return "__status__"
            if target == "deck" and any(t in low for t in ("render", "export", "preview",
                                                           "pdf", "png")):
                return preview.get("pdf") or preview.get("png") or ""
            return artifacts.get(target) or ""
    return ""


def write(out_dir, *, case_id, status, status_reason, artifacts, brief, plan, ledger,
          qa_pack, editorial, evidence, preview, deck_checks, media_report, versions,
          scan, pdf_report):
    contract = (scan.get("contract") or {}).get("output_contract") or {}
    resolved, provenance = {}, {}
    for key in contract:
        value = _resolve(key, artifacts, preview)
        if value == "__status__":
            resolved[key] = status
            provenance[key] = "filled:status"
        elif value:
            resolved[key] = value
            provenance[key] = "filled:artifact"
        else:
            resolved[key] = {"pointer": artifacts.get("deck") or "",
                             "note": "该字段未在本次产物中直接对应，见 artifacts"}
            provenance[key] = "pointer_only"

    errors = [c for c in editorial.get("checks", []) if not c["ok"] and c["level"] == "error"]
    result = dict(resolved)
    result.update({
        "case_id": case_id,
        "status": status,
        "status_reason": status_reason,
        "artifacts": artifacts,
        "deck": artifacts.get("deck"),
        "slide_count": len(plan["slides"]),
        "deliverable": {
            "audience": brief["audience"]["raw"],
            "audience_kind": brief["audience"]["kind"],
            "goal": brief["goal"]["raw"],
            "duration_minutes": brief["duration_minutes"],
            "usable_seconds": brief["usable_seconds"],
            "slide_count": brief["slide_count"],
            "narrative_pattern": plan.get("pattern"),
            "language": brief["language"],
            "time_seconds_total": sum(int(s.get("time_seconds") or 0)
                                      for s in plan["slides"]),
        },
        "claims": {"count": len(ledger["claims"]), "stats": ledger.get("stats"),
                   "ledger": artifacts.get("ledger")},
        "qa": {"count": qa_pack.get("count"), "missing_types": qa_pack.get("missing_types"),
               "pack": artifacts.get("qa")},
        "evidence": {"coverage": evidence.get("coverage"),
                     "exact_lines": evidence.get("exact_lines"),
                     "rewritten_lines": evidence.get("rewritten_lines"),
                     "unmatched_lines": evidence.get("unmatched_lines"),
                     "map": artifacts.get("evidence")},
        "checks": {"editorial": editorial.get("summary"),
                   "editorial_failed": editorial.get("errors"),
                   "editorial_warnings": editorial.get("warnings"),
                   "file_level": ("%d/%d" % (deck_checks.get("passed", 0),
                                             deck_checks.get("total", 0))
                                  if deck_checks else "not_run"),
                   "editorial_file": artifacts.get("editorial"),
                   "file_level_file": artifacts.get("checks")},
        "template": {"path": brief["template"].get("path"),
                     "adoption": brief["template"].get("adoption"),
                     "canvas": brief["template"].get("canvas"),
                     "note": ("采用模板画布/字体/配色，母版由本 skill 重建"
                              if brief["template"].get("adopted")
                              else "未提供模板或未能采用，使用自带 16:9 版式")},
        "sources": [{"path": item["path"], "chars": item["chars"]}
                    for item in scan.get("text") or []],
        "source_extractors": scan.get("extractors") or {},
        "pdf_figures": {"engine": pdf_report.get("engine"),
                        "extracted": pdf_report.get("extracted", 0),
                        "requested": pdf_report.get("requested", 0)},
        "figures": media_report,
        "versions": versions,
        "uncertainty": plan.get("uncertainty") or [],
        "change_record": plan.get("changes") or [],
        "contract_provenance": provenance,
        "preview": {"mode": preview.get("mode"), "pdf": preview.get("pdf"),
                    "png": preview.get("png"), "notes": preview.get("notes")},
        "model_note": "本 skill 只用输入材料与本地工具；未调用外部模型，未编造未写明的数据。",
    })

    if errors:
        result["status_reason"] = "编辑检查有 %d 项 error 未过：%s" % (
            len(errors), ", ".join(c["id"] for c in errors))
    path = os.path.join(out_dir, "result.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return result, path


def decide(editorial, deck_checks, preview, artifacts):
    """Honest status: an export that did not happen cannot be a success."""
    errors = [c for c in editorial.get("checks", []) if not c["ok"] and c["level"] == "error"]
    deck_errors = [c for c in (deck_checks or {}).get("checks", [])
                   if not c["ok"] and c["level"] == "error"]
    if not artifacts.get("deck"):
        return "failed", "没有写出 talk.pptx"
    if errors or deck_errors:
        return "partial", "产物齐备但存在未通过的 error 级检查（见 EDITORIAL_CHECK.json / CHECKS.json）"
    if not (preview.get("pdf") or preview.get("png")):
        return "partial", "全部编辑与文件检查通过，但本轮没有渲染器，导出渲染一项未完成"
    return "success", "编辑检查与文件自检全过，导出件可复核"
