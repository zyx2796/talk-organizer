"""Orchestrator: /input in, a talk package out.

Order is deliberate and matches the argument the task makes:

    brief  ->  ledger  ->  narrative  ->  Q&A  ->  deck  ->  evidence  ->  checks

The brief fixes the three numbers before any page exists.  The ledger makes every
claim traceable before it is written.  The narrative spends the time budget.  The
deck is written before it is judged: the evidence map and the checks read the
*written file*, not the plan, because a plan that was never rendered proves
nothing about the page.

If a stage fails, the run keeps what it has, writes an honest `result.json` and a
`LIMITS.md` that names the failure -- it never upgrades a broken stage to a pass.
"""

import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import brief as brief_mod          # noqa: E402
import editorial as editorial_mod  # noqa: E402
import evidence as evidence_mod    # noqa: E402
import figs as figs_mod            # noqa: E402
import ledger as ledger_mod        # noqa: E402
import narrative as narrative_mod  # noqa: E402
import pdf_figs                    # noqa: E402
import pptx_read                   # noqa: E402
import qa as qa_mod                # noqa: E402
import scan as scan_mod            # noqa: E402
import talk_build                  # noqa: E402
import talk_docs                   # noqa: E402
import talk_result                 # noqa: E402
import validate as validate_mod    # noqa: E402
import version as version_mod      # noqa: E402

DECK_NAME = "talk.pptx"


def prepare(*dirs):
    for path in dirs:
        os.makedirs(path, exist_ok=True)


def _material_text(found):
    return "\n".join((block.get("text") or "") for block in found.get("blocks") or [])


def _pick_pdf(found, input_dir):
    candidates = [rel for rel in found.get("files") or [] if rel.lower().endswith(".pdf")]
    if not candidates:
        return ""
    candidates.sort(key=lambda rel: (0 if "paper" in rel.lower() or "main" in rel.lower() else 1,
                                     len(rel)))
    return os.path.join(input_dir, candidates[0])


def _artifacts(out_dir):
    names = {
        "deck": DECK_NAME,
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
        "input": "INPUT.json",
    }
    out = {}
    for key, name in names.items():
        path = os.path.join(out_dir, name)
        if os.path.isfile(path):
            out[key] = path
    return out


def run(input_dir, out_dir, work_dir):
    input_dir = os.path.abspath(input_dir)
    out_dir = os.path.abspath(out_dir)
    work_dir = os.path.abspath(work_dir)
    prepare(out_dir, work_dir, os.path.join(work_dir, "media"))

    found = scan_mod.scan(input_dir)
    found["input"] = input_dir

    # ---- 1. brief: audience, goal, minutes, pages, language
    brief = brief_mod.build(found)
    template_rel = brief["template"].get("path") or ""
    template_path = os.path.join(input_dir, template_rel) if template_rel else ""
    profile = talk_build.template_profile(template_path)
    adoption = talk_build.adopt(profile)
    brief["template"].update({
        "canvas": profile.get("canvas_in"),
        "fonts": profile.get("fonts"),
        "layout_count": len(profile.get("layouts") or []),
        "slide_count_in_template": profile.get("slide_count"),
        "adopted": adoption.get("adopted", False),
        "adoption": adoption,
        "readable": profile.get("readable"),
    })
    if template_rel and not adoption.get("adopted"):
        brief["uncertainty"].append({
            "kind": "template_not_adopted",
            "detail": "输入给了模板 %s，但未能读取到可用的画布/字体/配色。" % template_rel,
            "handling": "按自带 16:9 版式生成，并在 LIMITS.md 明确说明模板未采用。"})
    brief_mod.write(brief, work_dir)

    # ---- 2. figures: registry from captions, bitmaps from the PDF when possible
    registry = figs_mod.build_registry(found["blocks"], found["images"])
    pdf_path = _pick_pdf(found, input_dir)
    pdf_report = pdf_figs.extract(pdf_path, registry, os.path.join(work_dir, "media"))
    if pdf_report.get("notes"):
        for note in pdf_report["notes"]:
            brief["uncertainty"].append({"kind": "pdf_figures", "detail": note,
                                         "handling": "页面保留图号引用，不伪造图形。"})

    # ---- 3. ledger: every sentence that could go on a page
    led = ledger_mod.build(found, brief, registry)

    # ---- 4. narrative: pattern, page count, times, notes
    plan = narrative_mod.build(led, brief, registry)
    plan["deck_name"] = DECK_NAME
    plan["pdf_figures"] = pdf_report

    # ---- 5. Q&A bound to the same ledger
    qa_pack = qa_mod.build(led, plan, brief)
    plan["qa"] = qa_pack
    if len(plan["slides"]) < brief["slide_count"]:
        narrative_mod.add_qa_page(plan, qa_pack, brief)

    # ---- 6. deck
    deck_path, media_report = talk_build.build_deck(plan, found, out_dir)
    talk_build.layout_proof(deck_path, plan, work_dir)

    # ---- 7. evidence from the written file, not from the plan
    try:
        deck = pptx_read.read_deck(deck_path)
    except Exception as error:
        deck = {"slides": []}
        plan["uncertainty"].append({"kind": "deck_read_failed",
                                    "detail": "写出的 deck 无法被自身的读包器打开：%s"
                                              % str(error)[:160],
                                    "handling": "证据映射留空，状态降为 partial。"})
    material = _material_text(found)
    evidence = evidence_mod.map_deck(deck, found["blocks"], material) if deck["slides"] else {
        "slides": [], "coverage": 0.0, "exact_lines": 0, "rewritten_lines": 0,
        "unmatched_lines": 0}

    # ---- 8. preview (real render or honest unavailable)
    preview = talk_build.render(deck_path, out_dir, work_dir)

    # ---- 9. file-level checks
    checks = validate_mod.validate(out_dir, plan, found, {})

    # ---- 10. editorial checks
    ed = editorial_mod.check(plan, led, brief, qa_pack, preview, checks, evidence)

    # ---- 11. documents
    talk_docs.brief_md(brief, out_dir)
    talk_docs.ledger_files(led, plan, out_dir)
    talk_docs.storyboard(plan, brief, out_dir)
    talk_docs.run_of_show(plan, brief, out_dir)
    talk_docs.speaker_notes(plan, out_dir)
    talk_docs.qa_files(qa_pack, out_dir)
    talk_docs.evidence_files(evidence, out_dir)
    talk_docs.editorial_files(ed, out_dir)
    talk_docs.change_log(plan, out_dir)
    talk_docs.report_md(plan, brief, led, qa_pack, ed, evidence, preview, out_dir)
    talk_docs.limits_md(plan, brief, led, qa_pack, ed, preview, checks, out_dir)

    with open(os.path.join(out_dir, "SLIDE_PLAN.json"), "w", encoding="utf-8") as handle:
        json.dump(_plan_payload(plan), handle, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "INPUT.json"), "w", encoding="utf-8") as handle:
        json.dump({"input_dir": input_dir, "files": found.get("files"),
                   "task_chars": len(found.get("task") or ""),
                   "blocks": len(found.get("blocks") or []),
                   "images": [{"path": img["path"], "pixels": [img["w"], img["h"]]}
                              for img in found.get("images") or []],
                   "case_id": found.get("case_id")}, handle, ensure_ascii=False, indent=2)
    try:
        import docs as docs_mod
        docs_mod.source_map(found, out_dir)
        docs_mod.checks_file(checks, out_dir)
    except Exception:
        pass

    # ---- 12. versions
    versions = []
    try:
        store = version_mod.Store(out_dir)
        entry = store.record(deck_path, reason="v1：按 brief 生成，%d 页 / %d 秒"
                                              % (len(plan["slides"]),
                                                 sum(int(s.get("time_seconds") or 0)
                                                     for s in plan["slides"])))
        versions = store.latest() or [entry]
    except Exception as error:
        plan["uncertainty"].append({"kind": "version_log_failed",
                                    "detail": str(error)[:160],
                                    "handling": "VERSIONS.json 未写出，交付文件仍在。"})

    # ---- 13. result.json
    artifacts = _artifacts(out_dir)
    status, reason = talk_result.decide(ed, checks, preview, artifacts)
    result, _path = talk_result.write(
        out_dir, case_id=found.get("case_id") or brief.get("case_id") or "case",
        status=status, status_reason=reason, artifacts=artifacts, brief=brief, plan=plan,
        ledger=led, qa_pack=qa_pack, editorial=ed, evidence=evidence, preview=preview,
        deck_checks=checks, media_report=media_report, versions=versions, scan=found,
        pdf_report=pdf_report)
    return result


def _plan_payload(plan):
    """The plan as data a reader can re-run: no bytes, no objects."""
    slides = []
    for index, slide in enumerate(plan["slides"], 1):
        figure = slide.get("figure_ref") or {}
        slides.append({
            "slide": index, "role": slide.get("role"), "layout": slide.get("layout"),
            "title": slide.get("title"), "bullets": [b["text"] for b in slide.get("bullets") or []],
            "claim_ids": slide.get("claim_ids") or [],
            "time_seconds": slide.get("time_seconds"),
            "figure": ({"id": figure.get("id"), "locator": figure.get("locator")}
                       if figure else None),
            "notes": slide.get("notes"),
        })
    return {"schema": "talk-plan/1.0", "pattern": plan.get("pattern"),
            "document_title": plan.get("document_title"),
            "constraints": plan.get("limits"),
            "total_seconds": sum(int(s.get("time_seconds") or 0) for s in plan["slides"]),
            "slides": slides,
            "deferred_claims": plan.get("deferred_claims"),
            "uncertainty": plan.get("uncertainty"),
            "changes": plan.get("changes")}


def fallback(input_dir, out_dir, work_dir, error):
    """Nothing else worked: still leave an honest result and a readable one-pager."""
    prepare(out_dir, work_dir)
    case_id = os.path.basename(os.path.abspath(input_dir)) or "case"
    try:
        found = scan_mod.scan(input_dir)
        case_id = found.get("case_id") or case_id
    except Exception:
        found = {}
    result = {
        "case_id": case_id,
        "status": "failed",
        "status_reason": "流水线在生成前失败：%s" % str(error)[:200],
        "artifacts": {},
        "uncertainty": [{"kind": "run_failed", "detail": str(error)[:400],
                         "handling": "未生成 deck；保留诊断信息供重跑。"}],
        "change_record": [],
        "traceback_tail": traceback.format_exc()[-1200:],
        "deliverable": None,
    }
    path = os.path.join(out_dir, "result.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "LIMITS.md"), "w", encoding="utf-8") as handle:
        handle.write("# 限制与不确定（LIMITS）\n\n本次运行失败，没有产出 deck。\n\n"
                     "- 失败原因：%s\n- 诊断尾部：\n\n```\n%s\n```\n"
                     % (str(error)[:300], traceback.format_exc()[-800:]))
    return result
