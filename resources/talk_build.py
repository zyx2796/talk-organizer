"""Write the deck, adopting the organizer's template, and render it for real.

Two decisions worth stating, because both are visible in the artifacts:

1. **The template is honoured at the level it can be honoured from text.**  The
   canvas, the theme's fonts and its colour scheme are read out of the supplied
   `.pptx` and applied to every page, so a 4:3 slot does not get a 16:9 deck and
   a venue's typeface is not replaced by ours.  What is *not* claimed is a
   byte-identical transplant of someone else's master parts; the master is
   regenerated from `pptlib/tmpl.py`, and `result.json` says exactly that.
2. **A preview is a render or it is nothing.**  When no renderer exists, the run
   reports `unavailable` and writes no PNG.  A drawn approximation of the layout
   is kept in the work directory as an internal layout proof, never as `preview`
   in the output, because an inspection artifact that is not the real page is how
   "exported" becomes a false statement.
"""

import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET

import pptx_read
from pptlib import ooxml, tmpl

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
EMU = 914400.0
MIN_CANVAS = (5.0, 3.0)
MAX_CANVAS = (30.0, 20.0)


# ------------------------------------------------------------------ template --
def _lum(hex_colour):
    try:
        value = hex_colour.lstrip("#")
        r, g, b = (int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except Exception:
        return 0.5
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _theme(path):
    """Fonts and scheme colours from the template's theme, in theme order."""
    out = {"fonts": {}, "colours": {}}
    try:
        pkg = pptx_read.Package(path)
    except Exception:
        return out
    theme_part = ""
    for name in pkg.parts:
        if name.startswith("ppt/theme/") and name.endswith(".xml"):
            theme_part = name
            break
    if not theme_part:
        return out
    try:
        root = ET.fromstring(pkg.parts[theme_part])
    except Exception:
        return out
    for tag, key in (("a:majorFont", "major"), ("a:minorFont", "minor")):
        node = root.find(".//%s" % tag, NS)
        if node is None:
            continue
        latin = node.find("a:latin", NS)
        ea = node.find("a:ea", NS)
        out["fonts"][key] = {"latin": latin.get("typeface") if latin is not None else "",
                             "ea": ea.get("typeface") if ea is not None else ""}
    scheme = root.find(".//a:clrScheme", NS)
    if scheme is not None:
        for child in list(scheme):
            name = child.tag.split("}")[-1]
            srgb = child.find("a:srgbClr", NS)
            sysc = child.find("a:sysClr", NS)
            value = None
            if srgb is not None:
                value = srgb.get("val")
            elif sysc is not None:
                value = sysc.get("lastClr")
            if value:
                out["colours"][name] = value.upper()
    return out


def template_profile(path):
    """Everything about the template a builder is allowed to act on."""
    profile = {"path": path, "canvas_in": None, "fonts": {}, "colours": {},
               "layouts": [], "slide_count": 0, "readable": False}
    if not path or not os.path.isfile(path):
        return profile
    try:
        pkg = pptx_read.Package(path)
    except Exception as error:
        profile["error"] = "模板无法打开：%s" % str(error)[:120]
        return profile
    canvas = pkg.slide_size
    if canvas and canvas[0] and canvas[1]:
        profile["canvas_in"] = [round(canvas[0], 3), round(canvas[1], 3)]
    theme = _theme(path)
    profile["fonts"] = theme["fonts"]
    profile["colours"] = theme["colours"]
    for name, data in pkg.parts.items():
        if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", name):
            try:
                root = ET.fromstring(data)
                profile["layouts"].append({"part": name, "name": root.get("name") or "",
                                           "type": root.get("type") or ""})
            except Exception:
                continue
    profile["layouts"].sort(key=lambda item: item["part"])
    profile["slide_count"] = len(pkg.slides())
    profile["readable"] = True
    return profile


def adopt(profile):
    """Apply canvas, fonts and scheme colours to the generator; report what stuck."""
    applied = {"canvas": False, "fonts": [], "colours": [], "notes": []}
    canvas = profile.get("canvas_in")
    if canvas and MIN_CANVAS[0] <= canvas[0] <= MAX_CANVAS[0] \
            and MIN_CANVAS[1] <= canvas[1] <= MAX_CANVAS[1]:
        old_w, old_h = tmpl.CANVAS_IN
        tmpl.CANVAS_IN = (float(canvas[0]), float(canvas[1]))
        # the title/section layouts carry absolute inches tuned for 13.333 x 7.5;
        # scale them, or a 4:3 canvas gets a title that runs off the right edge
        scale_x = tmpl.CANVAS_IN[0] / old_w
        scale_y = tmpl.CANVAS_IN[1] / old_h
        for layout in ("title", "section"):
            boxes = tmpl.LAYOUTS[layout]["placeholders"]
            tmpl.LAYOUTS[layout]["placeholders"] = [
                (name, label, x * scale_x, y * scale_y, w * scale_x, h * scale_y)
                for name, label, x, y, w, h in boxes]
        applied["canvas"] = True
        applied["notes"].append("画布按模板改为 %.2f×%.2f 英寸" % tmpl.CANVAS_IN)
    elif canvas:
        applied["notes"].append("模板画布 %s 英寸超出可用范围，保留自带 16:9" % (canvas,))

    fonts = profile.get("fonts") or {}
    major = (fonts.get("major") or {})
    minor = (fonts.get("minor") or {})
    latin = (major.get("latin") or minor.get("latin") or "").strip()
    ea = (major.get("ea") or minor.get("ea") or "").strip()
    if latin:
        tmpl.FONTS["latin"] = latin
        applied["fonts"].append("latin=%s" % latin)
    if ea:
        tmpl.FONTS["ea"] = ea
        applied["fonts"].append("ea=%s" % ea)

    colours = profile.get("colours") or {}
    ink = colours.get("dk1")
    paper = colours.get("lt1") or colours.get("lt2")
    accent = colours.get("accent1")
    accent2 = colours.get("accent2")
    # a dark template would invert a light deck; refuse rather than ship a page
    # that is unreadable when projected
    if paper and _lum(paper) < 0.55:
        applied["notes"].append("模板底色偏暗（lt1=%s），为可读性保留浅色版式" % paper)
    elif ink and _lum(ink) > 0.65:
        applied["notes"].append("模板正文色偏亮（dk1=%s），保留深色正文" % ink)
    else:
        if ink:
            tmpl.PALETTE["ink"] = ink
            applied["colours"].append("ink=%s" % ink)
        if paper:
            tmpl.PALETTE["paper"] = paper
            applied["colours"].append("paper=%s" % paper)
        if accent:
            tmpl.PALETTE["accent"] = accent
            applied["colours"].append("accent=%s" % accent)
        if accent2:
            tmpl.PALETTE["accent2"] = accent2
            applied["colours"].append("accent2=%s" % accent2)

    applied["adopted"] = bool(applied["canvas"] or applied["fonts"] or applied["colours"])
    applied["level"] = ("canvas+fonts+colours" if applied["canvas"] and applied["fonts"]
                        else "partial")
    return applied


# --------------------------------------------------------------------- build --
def _slug(text, limit=28):
    return (re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "_", str(text or "")).strip("_")[:limit]
            or "figure")


def _fit(box, width_px, height_px):
    if not width_px or not height_px:
        return dict(box)
    scale = min(box["w"] / float(width_px), box["h"] / float(height_px))
    w, h = width_px * scale, height_px * scale
    return {"x": box["x"] + (box["w"] - w) / 2.0,
            "y": box["y"] + (box["h"] - h) / 2.0, "w": w, "h": h}


def _figure_source(figure, images_by_path):
    """A path and pixel size for the exhibit, from an extracted PNG or an input image."""
    if not figure:
        return None, None
    for candidate in figure.get("image_files") or []:
        path = candidate.get("path") if isinstance(candidate, dict) else candidate
        pixels = (candidate.get("pixels") if isinstance(candidate, dict) else None) or [0, 0]
        if path and os.path.isfile(path):
            return path, pixels
    for rel in figure.get("images") or []:
        image = images_by_path.get(rel)
        if image:
            return image["abs"], [image["w"], image["h"]]
    return None, None


def build_deck(plan, scan, out_dir):
    deck = ooxml.Deck(title=plan.get("document_title") or "", author="talk-organizer")
    media_report = []
    images_by_path = {image["path"]: image for image in scan.get("images") or []}
    added = {}

    for order, slide in enumerate(plan["slides"], 1):
        figure = slide.get("figure_ref")
        if figure:
            path, pixels = _figure_source(figure, images_by_path)
            if path:
                with open(path, "rb") as handle:
                    blob = handle.read()
                ext = os.path.splitext(path)[1].lower().lstrip(".") or "png"
                if ext in ("jpeg", "jpg"):
                    ext = "jpg"
                name = "%02d_%s.%s" % (order, _slug(figure.get("id")), ext)
                if name not in added:
                    deck.add_media(name, blob)
                    added[name] = True
                box = _fit(tmpl.geometry("content", True)["pic"],
                           pixels[0] if pixels else 0, pixels[1] if pixels else 0)
                slide["figure"] = {"media": name, "box": box, "source": path,
                                   "pixels": pixels or [], "ext": ext}
                slide["badge"] = _badge(figure)
                slide["caption"] = _caption(figure)
                media_report.append({"slide": order, "figure": figure.get("id"),
                                     "file": os.path.basename(path), "mode": "embedded",
                                     "pixels": pixels or []})
            else:
                slide.pop("figure", None)
                slide["badge"] = _badge(figure)
                slide["caption"] = _caption(figure)
                media_report.append({"slide": order, "figure": figure.get("id"),
                                     "mode": "reference_only",
                                     "reason": "只有图号与图注，没有可提取的位图"})
        deck.add_slide(slide)

    path = os.path.join(out_dir, "talk.pptx")
    deck.write(path)
    return path, media_report


def _badge(figure):
    bits = [figure.get("id") or ""]
    if figure.get("locator"):
        bits.append(figure["locator"])
    return "证据 · " + " · ".join(bit for bit in bits if bit)


def _caption(figure):
    caption = re.sub(r"\s+", " ", figure.get("caption") or "").strip()
    if len(caption) > 150:
        caption = caption[:147].rstrip(" ,;，；") + "…"
    locator = figure.get("locator") or ""
    return ("%s（%s）" % (caption, locator)) if locator else caption


# -------------------------------------------------------------------- render --
def find_renderer():
    for name in ("soffice", "libreoffice", "soffice.exe", "libreoffice.exe"):
        found = shutil.which(name)
        if found:
            return found
    for guess in ("/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice",
                  "/opt/libreoffice/program/soffice",
                  r"C:\Program Files\LibreOffice\program\soffice.exe"):
        if os.path.isfile(guess):
            return guess
    return ""


def _file_url(path):
    path = os.path.abspath(path).replace("\\", "/")
    for char, code in (("%", "%25"), (" ", "%20"), ("#", "%23")):
        path = path.replace(char, code)
    return "file://" + (path if path.startswith("/") else "/" + path)


def render(deck_path, out_dir, work_dir):
    """Real PDF/PNG or an honest `unavailable`."""
    report = {"mode": "unavailable", "pdf": "", "png": "", "renderer": "", "notes": []}
    renderer = find_renderer()
    if not renderer:
        report["notes"].append("容器内没有 LibreOffice/soffice，无法生成真实导出；"
                              "按可编辑 PPTX 交付并在 LIMITS.md 记录。")
        return report
    profile = tempfile.mkdtemp(prefix="lo-")
    env = dict(os.environ)
    home = os.path.join(profile, "home")
    os.makedirs(home, exist_ok=True)
    env.update({"HOME": home, "TMPDIR": profile, "TMP": profile, "TEMP": profile})
    try:
        import subprocess
        subprocess.run([renderer, "--headless", "--norestore", "--nologo", "--nolockcheck",
                        "--nodefault", "-env:UserInstallation=" + _file_url(profile),
                        "--convert-to", "pdf", "--outdir", out_dir, deck_path],
                       capture_output=True, timeout=300, env=env)
        target = os.path.join(out_dir, os.path.splitext(os.path.basename(deck_path))[0] + ".pdf")
        if os.path.isfile(target) and os.path.getsize(target) > 1000:
            with open(target, "rb") as handle:
                head = handle.read(5)
            if head == b"%PDF-":
                report.update({"mode": "soffice", "renderer": renderer, "pdf": target})
                report["png"] = _first_png(target, out_dir)
        else:
            report["notes"].append("soffice 未产出 PDF（可能缺少字体或超时）。")
    except Exception as error:
        report["notes"].append("soffice 调用失败：%s" % str(error)[:160])
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return report


def _first_png(pdf_path, out_dir):
    tool = shutil.which("pdftoppm")
    if not tool:
        return ""
    try:
        import subprocess
        base = os.path.join(out_dir, "preview")
        subprocess.run([tool, "-r", "150", "-png", "-f", "1", "-l", "1", pdf_path, base],
                       capture_output=True, timeout=180)
        for name in sorted(os.listdir(out_dir)):
            if name.startswith("preview") and name.endswith(".png"):
                return os.path.join(out_dir, name)
    except Exception:
        return ""
    return ""


def layout_proof(deck, plan, work_dir):
    """An internal box map for debugging overflow -- never shipped as a preview."""
    lines = []
    for index, slide in enumerate(plan["slides"], 1):
        boxes = []
        for shape in slide.get("bullets") or []:
            boxes.append(shape["text"][:40])
        lines.append({"slide": index, "role": slide.get("role"),
                      "title": slide.get("title"), "bullets": boxes,
                      "has_figure": bool(slide.get("figure")),
                      "seconds": slide.get("time_seconds")})
    import json
    path = os.path.join(work_dir, "layout_proof.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(lines, handle, ensure_ascii=False, indent=2)
    return path
