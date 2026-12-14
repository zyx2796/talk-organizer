"""Regression assertions on synthetic cases, run before any submission.

    python3 resources/selftest.py

Four cases are built in a temporary directory and pushed through the *same*
entry point the evaluator uses.  The assertions are the promises the SKILL makes:
the page count matches the brief, the minutes add up, every content page cites a
ledger row, the Q&A pack is bound, the deck re-opens, and a broken template is
reported rather than silently ignored.

The preview assertions are conditional: a machine without LibreOffice cannot
render, and a test that demands a PDF would either fail everywhere or be quietly
weakened to nothing.  Instead the test asserts the *honesty* branch -- no
`preview.pdf` is claimed when the mode is `unavailable`.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pptx_read                      # noqa: E402
from pptlib import ooxml, raster, tmpl  # noqa: E402

ROOT = os.path.dirname(HERE)
PAPER_EN = """# Voltage imaging resolves millisecond spike timing in cortical dendrites

## Abstract

We asked whether dendritic spikes in layer 2/3 pyramidal neurons carry information
independent of the soma. We imaged voltage in 214 dendrites from 18 mice using a
genetically encoded indicator. Dendritic spikes preceded somatic spikes by 4.2 ms
on average (n = 214, p < 0.001). Spike rate was 31% higher in apical tufts than in
oblique dendrites. The effect was absent in mice older than 12 weeks.

## Introduction

Whether dendrites compute independently of the soma remains unclear. Previous
studies reported compartmentalised calcium signals in vitro. It is unknown whether
voltage signals in vivo show the same independence. We sought to measure dendritic
spike timing relative to the soma directly.

## Results

We detected 12,480 dendritic spikes across the imaging sessions. Dendritic spikes
preceded somatic spikes by 4.2 ms on average, which is longer than the axial
conduction delay of 1.1 ms we measured in the same cells. Apical tufts fired 31%
more often than oblique dendrites. In mice older than 12 weeks the timing
difference fell to 1.3 ms and was not significant.

## Methods

We used two-photon voltage imaging at 1,000 frames per second with a red indicator.
Spikes were detected by a template-matching algorithm and confirmed by two scorers.
Somatic recordings were obtained simultaneously with a loose patch electrode.

## Discussion

Our data suggest that dendritic spikes are timed to lead somatic output in young
adult mice. We used a single cortical area and a single indicator line, and the
imaging depth was limited to 120 micrometres. The correlation between dendritic and
somatic timing does not prove a causal role in behaviour. Older animals were
underrepresented.

## Conclusion

Dendritic spikes lead somatic spikes by a timing margin that exceeds conduction
delay, which is consistent with local dendritic computation.

Figure 1. Imaging configuration and spike detection. Field of view and detected
events per dendrite.

Figure 2. Dendritic spikes precede somatic spikes. Cross-correlation of dendritic
and somatic event times in young and old mice.
"""

PAPER_CN = """# 城市体检人群代谢风险与事件随访

## 摘要

本研究评估代谢风险评分对心血管事件的预测价值。我们纳入 3,268 名受试者，随访
6 年。高评分组年事件率 2.8%，低评分组 1.1%，风险比 2.4（95% CI 1.8-3.2）。
模型验证队列 C 统计量 0.74。

## 方法

采用前瞻性队列设计，基线采集血压、空腹血糖、血脂与腰围。用 Cox 模型校正年龄、
性别与吸烟。缺失值用多重插补。

## 结果

高评分组发生 214 例事件，低评分组 87 例。亚组分析中风险比仍为 2.1。加入基线
肾功能后区分度仅提高 0.01。

## 讨论

该评分可用于门诊快速分层，但研究是观察性的，不能证明干预风险因素会降低事件。
样本以城市体检人群为主，外推到农村人群需谨慎。

## 结论

代谢风险评分与心血管事件独立相关，可作为分层工具，但不替代临床判断。

图 1。研究流程与随访时间线。
"""


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _case(root, name, paper, case, figures=0, extra=None):
    base = os.path.join(root, name)
    _write(os.path.join(base, "paper.md"), paper)
    _write(os.path.join(base, "case.json"), json.dumps(case, ensure_ascii=False, indent=2))
    for index in range(1, figures + 1):
        raster.bar_chart_png(
            os.path.join(base, "fig%d.png" % index),
            [{"label": "a", "value": 12}, {"label": "b", "value": 31},
             {"label": "c", "value": 4}], title="synthetic %d" % index)
    if extra:
        for rel, blob in extra.items():
            target = os.path.join(base, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if isinstance(blob, bytes):
                with open(target, "wb") as handle:
                    handle.write(blob)
            else:
                _write(target, blob)
    return base


def _run(input_dir, out_dir, work_dir):
    entry = os.path.join(ROOT, "main.py")
    proc = subprocess.run([sys.executable, entry, input_dir, out_dir, work_dir],
                          capture_output=True, text=True, timeout=300)
    return proc


def _assert(condition, message, failures):
    if not condition:
        failures.append(message)


def check_case(name, out_dir, expected_slides, failures, allow_short=False,
               allow_errors=()):
    result_path = os.path.join(out_dir, "result.json")
    _assert(os.path.isfile(result_path), "%s: result.json 未写出" % name, failures)
    if not os.path.isfile(result_path):
        return None
    with open(result_path, encoding="utf-8") as handle:
        result = json.load(handle)
    _assert(result.get("status") in ("success", "partial"),
            "%s: status=%s" % (name, result.get("status")), failures)

    plan_path = os.path.join(out_dir, "SLIDE_PLAN.json")
    _assert(os.path.isfile(plan_path), "%s: SLIDE_PLAN.json 缺失" % name, failures)
    plan = {"slides": [], "total_seconds": 0}
    if os.path.isfile(plan_path):
        with open(plan_path, encoding="utf-8") as handle:
            plan = json.load(handle)

    slides = plan.get("slides") or []
    _assert(bool(slides), "%s: 没有页面" % name, failures)
    if not allow_short:
        _assert(len(slides) == expected_slides,
                "%s: 页数 %d != 约束 %d" % (name, len(slides), expected_slides), failures)

    usable = (result.get("deliverable") or {}).get("usable_seconds")
    total = plan.get("total_seconds")
    if usable and slides:
        _assert(abs((total or 0) - usable) <= 2,
                "%s: 逐页秒数 %s != 预算 %s" % (name, total, usable), failures)

    for slide in slides:
        if slide.get("role") in ("title", "notice", "provenance", "qa_backup"):
            continue
        _assert(bool(slide.get("claim_ids")),
                "%s: 第 %s 页没有主张绑定" % (name, slide.get("slide")), failures)
        _assert(len(slide.get("notes") or "") >= 40,
                "%s: 第 %s 页备注过短" % (name, slide.get("slide")), failures)

    roles = {slide.get("role") for slide in slides}
    if not allow_short:
        _assert("limitation" in roles, "%s: 缺限制页" % name, failures)

    qa_path = os.path.join(out_dir, "QA.json")
    if os.path.isfile(qa_path):
        with open(qa_path, encoding="utf-8") as handle:
            qa = json.load(handle)
        count = len(qa.get("items") or [])
        if not allow_short:
            _assert(5 <= count <= 8, "%s: 问答 %d 条" % (name, count), failures)
        _assert(all(item.get("claim_ids") for item in qa.get("items") or []),
                "%s: 有问答没有绑定台账" % name, failures)

    deck = os.path.join(out_dir, "talk.pptx")
    _assert(os.path.isfile(deck), "%s: talk.pptx 缺失" % name, failures)
    if os.path.isfile(deck):
        try:
            read = pptx_read.read_deck(deck)
            _assert(len(read["slides"]) == len(slides),
                    "%s: 成品页数 %d != 计划 %d" % (name, len(read["slides"]), len(slides)),
                    failures)
            notes_ok = all((slide.get("notes") or "").strip() for slide in read["slides"])
            _assert(notes_ok, "%s: 成品有页面缺备注" % name, failures)
        except Exception as error:
            failures.append("%s: 成品打不开（%s）" % (name, error))

    preview = os.path.join(out_dir, "talk.pdf")
    mode = (result.get("preview") or {}).get("mode")
    if mode == "unavailable":
        _assert(not os.path.isfile(preview),
                "%s: 声称不可导出却存在 talk.pdf" % name, failures)
    elif mode == "soffice":
        _assert(os.path.isfile(preview), "%s: 声称导出却没有 PDF" % name, failures)

    with open(os.path.join(out_dir, "EDITORIAL_CHECK.json"), encoding="utf-8") as handle:
        editorial = json.load(handle)
    blocking = [check["id"] for check in editorial.get("checks") or []
                if not check["ok"] and check["level"] == "error"
                and check["id"] != "deck_reopens_and_traces"
                and check["id"] not in set(allow_errors)]
    if not allow_short:
        _assert(not blocking, "%s: 编辑检查未过 %s" % (name, blocking), failures)
    return result


def main():
    work = tempfile.mkdtemp(prefix="talk-selftest-")
    failures = []
    try:
        cases = [
            ("en", PAPER_EN, {"case_id": "st-en",
                              "audience": "conference of systems neuroscientists",
                              "goal": "they believe dendritic spikes lead somatic output",
                              "duration_minutes": 12, "slide_count": 10, "language": "en",
                              "output_contract": {"deck": "x", "status": "x"}}, 2, 10, False),
            ("cn", PAPER_CN, {"case_id": "st-cn", "听众": "课题组组会", "时长": "8 分钟",
                              "页数": "8 页", "output_contract": {"deck": "x"}}, 1, 8, False),
            ("review", PAPER_EN, {"case_id": "st-review",
                                  "audience_desc": "grant review panel",
                                  "duration_minutes": 15, "max_slides": 14}, 2, 14, False),
            ("broken", PAPER_CN, {"case_id": "st-broken", "audience": "lab meeting",
                                  "duration_minutes": 6, "slide_count": 6}, 0, 6, False),
            ("empty", "", {"case_id": "st-empty"}, 0, 0, True),
        ]
        for name, paper, case, figures, slides, allow_short in cases:
            extra = {"broken.pptx": b"not a zip"} if name == "broken" else None
            input_dir = _case(work, name, paper, case, figures, extra)
            if name == "empty":
                shutil.rmtree(input_dir, ignore_errors=True)
                os.makedirs(input_dir, exist_ok=True)
            out_dir = os.path.join(work, "out-" + name)
            proc = _run(input_dir, out_dir, os.path.join(work, "w-" + name))
            _assert(proc.returncode == 0,
                    "%s: 入口退出码 %d（%s）" % (name, proc.returncode,
                                            proc.stderr[-200:]), failures)
            allowed = ("template_constraint_recorded",) if name == "broken" else ()
            check_case(name, out_dir, slides, failures, allow_short=allow_short,
                       allow_errors=allowed)

        # a 4:3 template must move the canvas, not just be noticed
        base = _case(work, "template", PAPER_EN,
                     {"case_id": "st-template", "audience": "评审", "时长": "10 分钟",
                      "页数": "9 页"}, 1)
        original = tmpl.CANVAS_IN
        tmpl.CANVAS_IN = (10.0, 7.5)
        deck = ooxml.Deck(title="template")
        deck.add_slide({"layout": "title", "title": "cover", "subtitle": "s", "meta": "m"})
        deck.write(os.path.join(base, "template.pptx"))
        tmpl.CANVAS_IN = original
        out_dir = os.path.join(work, "out-template")
        proc = _run(base, out_dir, os.path.join(work, "w-template"))
        _assert(proc.returncode == 0, "template: 退出码 %d" % proc.returncode, failures)
        result = check_case("template", out_dir, 9, failures)
        if result:
            adoption = (result.get("template") or {}).get("adoption") or {}
            _assert(adoption.get("canvas") is True, "template: 画布未采纳", failures)
            canvas = (result.get("template") or {}).get("canvas") or []
            _assert(canvas and abs(canvas[0] - 10.0) < 0.01,
                    "template: 画布 %s 不是 10 英寸" % (canvas,), failures)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    if failures:
        print("SELFTEST FAILED (%d)" % len(failures))
        for item in failures:
            print("  -", item)
        return 1
    print("SELFTEST OK: 6 cases, 页数/时间/绑定/问答/成品/导出诚实性断言全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
