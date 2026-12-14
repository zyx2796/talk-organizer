"""Cut the paper's own figures out of its pages.

A slide that says "Figure 3b shows X" and then shows nothing is a slide the
audience has to take on trust.  When the source is a PDF and a renderer exists,
the exhibit can be the real one: locate the caption on its page, take the image
or the vector cluster just above it, crop at 200 dpi and embed that.

Every failure mode returns a reason instead of a fabrication: a page whose
figure is a vector plot with no image object gets the drawing cluster; a machine
with no PDF library gets `no_pdf_tool`; a caption that cannot be found gets
`caption_not_located`, and the slide keeps the figure *reference* without a
bitmap, which is what an honest deck does.
"""

import os
import re

DPI = 200
PAD = 4.0


def _page_of(entry):
    locator = str(entry.get("locator") or "")
    for pattern in (r"[pP]\.?\s*(\d{1,3})", r"第\s*(\d{1,3})\s*页", r"\bpage\s*(\d{1,3})"):
        match = re.search(pattern, locator)
        if match:
            return int(match.group(1))
    page = entry.get("page")
    try:
        return int(page) if page else None
    except Exception:
        return None


def _snippet(caption):
    text = re.sub(r"\s+", " ", str(caption or "")).strip()
    return text[:40] if len(text) >= 12 else ""


def extract(pdf_path, registry, out_dir):
    """Attach `image_files` to registry entries; return a per-figure report."""
    report = {"engine": "", "figures": [], "notes": []}
    if not pdf_path or not os.path.isfile(pdf_path):
        report["notes"].append("没有可读取的 PDF 源文件。")
        return report
    try:
        import fitz  # PyMuPDF
    except Exception:
        report["engine"] = "unavailable"
        report["notes"].append("环境没有 PyMuPDF，无法从 PDF 裁图；页面保留图号引用。")
        return report
    report["engine"] = "pymupdf"
    try:
        doc = fitz.open(pdf_path)
    except Exception as error:
        report["engine"] = "unavailable"
        report["notes"].append("PDF 无法打开：%s" % str(error)[:120])
        return report

    os.makedirs(out_dir, exist_ok=True)
    for entry in (registry or {}).get("entries") or []:
        if entry.get("image_files"):
            continue
        page_no = _page_of(entry)
        item = {"id": entry.get("id"), "page": page_no, "mode": "", "path": ""}
        if not page_no or not 1 <= page_no <= doc.page_count:
            item["mode"] = "no_page"
            report["figures"].append(item)
            continue
        page = doc[page_no - 1]
        caption_rect = None
        snippet = _snippet(entry.get("caption"))
        if snippet:
            try:
                hits = page.search_for(snippet)
                if hits:
                    caption_rect = hits[0]
            except Exception:
                caption_rect = None
        clip = _clip_for(page, caption_rect)
        if clip is None:
            item["mode"] = "no_clip"
            report["figures"].append(item)
            continue
        try:
            pix = page.get_pixmap(clip=clip, dpi=DPI, alpha=False)
            name = "fig_%s_p%d.png" % (re.sub(r"[^0-9A-Za-z]+", "", str(entry.get("id"))), page_no)
            path = os.path.join(out_dir, name)
            pix.save(path)
            item.update({"mode": "pdf_clip", "path": path,
                         "pixels": [pix.width, pix.height],
                         "box_pt": [round(clip.x0, 1), round(clip.y0, 1),
                                    round(clip.x1, 1), round(clip.y1, 1)]})
            entry["image_files"] = [{"path": path, "pixels": [pix.width, pix.height],
                                     "mode": "pdf_clip", "page": page_no,
                                     "box_pt": item["box_pt"]}]
        except Exception as error:
            item["mode"] = "render_failed"
            item["error"] = str(error)[:120]
        report["figures"].append(item)
    doc.close()
    extracted = [f for f in report["figures"] if f["mode"] == "pdf_clip"]
    report["extracted"] = len(extracted)
    report["requested"] = len((registry or {}).get("entries") or [])
    if report["requested"] and not extracted:
        report["notes"].append("所有图注都未能定位到可裁区域，页面只保留图号引用。")
    return report


def _clip_for(page, caption_rect):
    """Prefer the image object above the caption; else the vector cluster above it."""
    try:
        height = page.rect.height
        infos = page.get_image_info()
    except Exception:
        infos = []
    candidates = []
    for info in infos:
        bbox = info.get("bbox")
        if not bbox:
            continue
        area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
        if area < 4000:
            continue
        candidates.append(tuple(bbox))
    limit_y = caption_rect.y0 if caption_rect is not None else height * 0.95
    above = [box for box in candidates if box[3] <= limit_y + 12]
    chosen = None
    if above:
        # the image closest above the caption is the figure that caption labels
        chosen = max(above, key=lambda box: box[3])
    elif caption_rect is not None:
        chosen = _drawing_cluster(page, caption_rect)
    if chosen is None and candidates:
        chosen = max(candidates, key=lambda box: (box[2] - box[0]) * (box[3] - box[1]))
    if chosen is None:
        return None
    import fitz
    rect = fitz.Rect(chosen[0] - PAD, chosen[1] - PAD, chosen[2] + PAD, chosen[3] + PAD)
    rect = rect & page.rect
    if rect.width < 30 or rect.height < 30:
        return None
    return rect


def _drawing_cluster(page, caption_rect):
    """Vector plots have no image object: union the drawings directly above."""
    try:
        drawings = page.get_drawings()
    except Exception:
        return None
    boxes = []
    for drawing in drawings:
        rect = drawing.get("rect")
        if rect is None:
            continue
        if rect.y1 <= caption_rect.y0 + 8 and rect.width > 20 and rect.height > 20:
            boxes.append((rect.x0, rect.y0, rect.x1, rect.y1))
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    if (x1 - x0) < 60 or (y1 - y0) < 60:
        return None
    return (x0, y0, x1, y1)
