"""
Screenshot rendering and HTML generation utilities.
"""
import io
import base64
from typing import Any, Optional, List, Dict

# PIL imports + type-safe alias for checkers
try:
    from PIL import Image as PIL_Image
    from PIL import ImageDraw as PIL_ImageDraw
    from PIL import ImageFont as PIL_ImageFont
except Exception:
    PIL_Image = None
    PIL_ImageDraw = None
    PIL_ImageFont = None

# Optional PDF renderer for screenshots (PyMuPDF)
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

import html as ihtml  # safe HTML escaping for table rendering

from utils.helpers import base_name


def _normalize_bbox_pct(bbox: List[float]) -> List[float]:
    """Accept [5,10,95,90] (0–100) or [0.05,0.10,0.95,0.90] (0–1). Returns 0–1."""
    try:
        vals = [float(x) for x in bbox]
        maxv = max(vals)
        if maxv > 1.0:  # assume percentages
            vals = [v / 100.0 for v in vals]
        # clamp
        vals[0] = max(0.0, min(1.0, vals[0]))
        vals[1] = max(0.0, min(1.0, vals[1]))
        vals[2] = max(0.0, min(1.0, vals[2]))
        vals[3] = max(0.0, min(1.0, vals[3]))
        return vals
    except Exception:
        return [0.0, 0.0, 1.0, 1.0]


def _pil_to_base64_png(img: Any) -> str:
    """Convert a PIL Image to a base64 PNG data URI."""
    try:
        b = io.BytesIO()
        img.save(b, format="PNG")
        b64 = base64.b64encode(b.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return ""


def _make_text_image(title: str, body: str, width: int = 1200, padding: int = 24) -> Optional[Any]:
    """Create a text-based placeholder image."""
    if PIL_Image is None:
        return None
    try:
        W = width
        H = 420
        img = PIL_Image.new("RGB", (W, H), (248, 249, 250))
        draw = PIL_ImageDraw.Draw(img)
        try:
            font_title = PIL_ImageFont.truetype("arial.ttf", 24)
            font_body = PIL_ImageFont.truetype("arial.ttf", 16)
        except Exception:
            font_title = PIL_ImageFont.load_default()
            font_body = PIL_ImageFont.load_default()
        draw.text((padding, padding), title, fill=(33, 37, 41), font=font_title)
        y = padding + 40
        max_chars = 110
        for line in [body[i:i+max_chars] for i in range(0, len(body), max_chars)]:
            draw.text((padding, y), line, fill=(52, 58, 64), font=font_body)
            y += 20
            if y > H - padding:
                break
        return img
    except Exception:
        return None


def _crop_image_by_bbox_pct(img: Any, bbox_pct: List[float]) -> Any:
    """Crop an image by bounding box percentages."""
    if PIL_Image is None or img is None:
        return img
    try:
        x1, y1, x2, y2 = _normalize_bbox_pct(bbox_pct)
        if x2 <= x1 or y2 <= y1:
            return img
        W, H = img.size
        box = (int(x1 * W), int(y1 * H), int(x2 * W), int(y2 * H))
        return img.crop(box)
    except Exception:
        return img


def _render_pdf_region_as_image(pdf_bytes: bytes, page_1based: int, bbox_pct: Optional[List[float]]) -> Optional[Any]:
    """Render a PDF page and crop to bbox if provided. Requires PyMuPDF."""
    if fitz is None or PIL_Image is None:
        return None
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        p = max(1, int(page_1based))
        if p > len(doc):
            p = len(doc)
        page = doc[p - 1]
        # Render at a good DPI for legibility
        zoom = 2.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = PIL_Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if isinstance(bbox_pct, list) and len(bbox_pct) == 4:
            img = _crop_image_by_bbox_pct(img, bbox_pct)
        return img
    except Exception:
        return None


def render_screenshots_html_for_step(step: Dict[str, Any], evidence_file_map: Dict[str, bytes]) -> str:
    """
    Build HTML with embedded <img> tags for any of:
      - step['evidence_screenshots'] (preferred if present)
      - step['relevant_sections'] (from your model output)
      - step['screenshot_capture_instructions'] (fallback hints)
    Supports: type=image (crop), type=pdf (render+crop via fitz), else placeholder.
    """
    # Collect normalized items
    items = []

    # case 1: already in evidence_screenshots format
    if isinstance(step.get("evidence_screenshots"), list) and step["evidence_screenshots"]:
        items.extend(step["evidence_screenshots"])

    # case 2: relevant_sections from your output
    if isinstance(step.get("relevant_sections"), list):
        for r in step["relevant_sections"]:
            src = str(r.get("source", "") or "")
            locator = r.get("locator") or {}
            typ = str(locator.get("type", "") or "")
            page = locator.get("page")
            bbox = locator.get("bbox_pct")
            items.append({
                "evidence_id": r.get("evidence_id", ""),
                "source": src,
                "type": typ or ("pdf" if src.lower().endswith(".pdf") else "image"),
                "page": page,
                "bbox_pct": bbox,
                "snippet": r.get("excerpt", "")
            })

    # case 3: screenshot_capture_instructions (useful if relevant_sections missing)
    if isinstance(step.get("screenshot_capture_instructions"), list):
        for r in step["screenshot_capture_instructions"]:
            src = str(r.get("source", "") or "")
            items.append({
                "evidence_id": r.get("evidence_id", ""),
                "source": src,
                "type": r.get("type", ""),
                "page": r.get("page"),
                "bbox_pct": r.get("bbox_pct"),
                "snippet": r.get("notes", "")
            })

    if not items:
        return ""

    blocks = []
    for i, shot in enumerate(items, start=1):
        evid = str(shot.get("evidence_id", "") or "")
        src = str(shot.get("source", "") or "")  # e.g., "Sample1a.pdf#p.1"
        typ = (shot.get("type") or "").lower()
        page = shot.get("page", None)
        bbox = shot.get("bbox_pct")
        data_uri = ""
        caption = f"{evid} — {src}".strip(" —")

        # Identify the underlying file bytes
        file_name = src.split("#", 1)[0].strip() if "#" in src else src
        file_key = base_name(file_name).lower() if file_name else ""
        raw = evidence_file_map.get(file_key)

        # Try to make an actual screenshot
        if raw:
            ext = file_key.split(".")[-1].lower()
            # PDF: render page + crop
            if (typ == "pdf" or ext == "pdf") and fitz is not None and PIL_Image is not None:
                try:
                    bb = _normalize_bbox_pct(bbox) if bbox else None
                    img = _render_pdf_region_as_image(raw, page if page is not None else 1, bb)
                    if img is not None:
                        data_uri = _pil_to_base64_png(img)
                except Exception:
                    data_uri = ""
            # Raster image: open + crop
            elif ext in ("png", "jpg", "jpeg", "tif", "tiff", "bmp", "gif") and PIL_Image is not None:
                try:
                    pil = PIL_Image.open(io.BytesIO(raw)).convert("RGB")
                    if isinstance(bbox, list) and len(bbox) == 4:
                        pil = _crop_image_by_bbox_pct(pil, bbox)
                    data_uri = _pil_to_base64_png(pil)
                except Exception:
                    data_uri = ""

        # If still no image (unsupported, missing libs), make a placeholder with snippet
        if not data_uri:
            title = f"Evidence: {file_name or evid}"
            body = shot.get("snippet", "") or "Relevant section preview not directly image-croppable here; see source and locator."
            placeholder = _make_text_image(title, body, width=1200, padding=24)
            if placeholder is not None:
                data_uri = _pil_to_base64_png(placeholder)

        if data_uri:
            blocks.append(
                f'<figure style="margin:10px 0;"><img src="{data_uri}" alt="{ihtml.escape(caption)}" style="width:100%;max-width:1200px;border:1px solid #ddd;border-radius:8px;"><figcaption style="font-size:12px;color:#555;margin-top:4px;">{ihtml.escape(caption)}</figcaption></figure>'
            )

    if not blocks:
        return ""

    return "<div class='section-title'>Evidence Screenshot(s)</div>" + "".join(blocks)

