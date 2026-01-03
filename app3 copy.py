import streamlit as st
import logging
from datetime import datetime
import io
import os
import json
import re
from pathlib import Path
import html as ihtml  # safe HTML escaping for table rendering
from typing import Any, Optional, List, Dict, TYPE_CHECKING
import time

# --- Load .env (optional) ---
try:
    from dotenv import load_dotenv, find_dotenv
    load_dotenv(find_dotenv(), override=False)
except Exception:
    pass

# --- Optional extractors ---
try:
    import pandas as pd
except Exception:
    pd = None

try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None

try:
    import docx  # python-docx
except Exception:
    docx = None

# PIL imports + type-safe alias for checkers
try:
    from PIL import Image as PIL_Image
    from PIL import ImageDraw as PIL_ImageDraw
    from PIL import ImageFont as PIL_ImageFont
except Exception:
    PIL_Image = None
    PIL_ImageDraw = None
    PIL_ImageFont = None

if TYPE_CHECKING:
    from PIL.Image import Image as PILImage
else:
    PILImage = Any  # runtime-safe alias

# --- Optional PDF renderer for screenshots (PyMuPDF) ---
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

# --- AWS Textract (optional) ---
try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except Exception:
    boto3 = None

# --- Logging ---
log_file = "app_log.log"
logging.basicConfig(
    filename=log_file,
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
def log_event(message: str): logging.info(message)

# =========================
# App Constants (your fixed paths)
# =========================
EVIDENCE_PROMPT_PATH = "audit_evidence_tagger_prompt_with_sample_id.txt"
WORKPAPER_PROMPT_PATH = "ITGC_Workpaper_Generator_Prompt_v2.txt"

# -------------------------
# Control/Test Plan "Enums"
# -------------------------
CONTROL_DETAILS = [
    {
        "id": "ITGC_AC_1",
        "description": "Obtain assurance that access administration for new users is appropriate",
        "assertions": ["Authorization", "Completeness", "Timeliness", "Accuracy", "Segregation of Duties"]
    }
]

TEST_PLAN_DESCRIPTIONS = [
    {
        "step_id": "TP-001",
        "description": "For each selected new SAP user, retrieve the ServiceNow (SN) ticket and verify that the request is documented in the ticketing system and references the correct user, system/client, and requested roles/entitlements.",
        "sampling_size": "per audit plan",
        "test_objective": "Validate that all new SAP user requests are formally documented in the ticketing system."
    },
    {
        "step_id": "TP-002",
        "description": "Review workflow history on each SN ticket to confirm the request was routed to the appropriate approval path (e.g., manager, application owner, role owner) in accordance with policy.",
        "sampling_size": "per audit plan",
        "test_objective": "Validate that new SAP user requests follow the prescribed routing and receive approvals from the appropriate authority."
    },
    {
        "step_id": "TP-003",
        "description": "Compare the approval timestamp(s) in the SN ticket to the SAP account creation timestamp to confirm approval occurred prior to provisioning; specifically verify role owner approval exists and is dated earlier than the account creation date.",
        "sampling_size": "per audit plan",
        "test_objective": "Validate that access was provisioned only after required role owner approval."
    },
    {
        "step_id": "TP-004",
        "description": "Extract the roles/entitlements requested in the SN ticket and compare them to the roles/entitlements assigned in SAP (e.g., SU01 or audit report) to confirm that access granted matches access requested.",
        "sampling_size": "per audit plan",
        "test_objective": "Validate accuracy of provisioning by ensuring granted access equals approved/requested access."
    }
]

# =========================
# Helpers
# =========================
def safe_read_bytes(uploaded_file):
    try:
        return uploaded_file.read()
    finally:
        try:
            uploaded_file.seek(0)
        except Exception:
            pass

def base_name(name: str) -> str:
    return Path(name).name.strip()

def extract_text_from_pdf(bytes_data: bytes, max_chars: int = 15000) -> str:
    if not PdfReader:
        return "[PDF content omitted: pypdf not installed]"
    try:
        reader = PdfReader(io.BytesIO(bytes_data))
        txts = []
        for i, page in enumerate(reader.pages):
            if len("".join(txts)) > max_chars:
                break
            try:
                txts.append(f"\n--- Page {i+1} ---\n" + (page.extract_text() or ""))
            except Exception:
                txts.append(f"\n--- Page {i+1} ---\n[Unreadable page]")
        return "".join(txts)[:max_chars]
    except Exception as e:
        return f"[PDF extraction error: {e}]"

def extract_text_from_docx(bytes_data: bytes, max_chars: int = 15000) -> str:
    if not docx:
        return "[DOCX content omitted: python-docx not installed]"
    try:
        d = docx.Document(io.BytesIO(bytes_data))
        text = "\n".join(p.text for p in d.paragraphs)
        return text[:max_chars]
    except Exception as e:
        return f"[DOCX extraction error: {e}]"

def extract_summary_from_xlsx(bytes_data: bytes, max_rows: int = 10, max_sheets: int = 6) -> str:
    if not pd:
        return "[XLSX structure omitted: pandas/openpyxl not installed]"
    try:
        bio = io.BytesIO(bytes_data)
        xls = pd.ExcelFile(bio)
        parts = [f"[Workbook with sheets: {', '.join(xls.sheet_names)}]"]
        for s in xls.sheet_names[:max_sheets]:
            try:
                df = pd.read_excel(xls, sheet_name=s, nrows=max_rows)
                csvish = df.to_csv(index=False)
                snippet = "\n".join(csvish.splitlines()[:12])
                parts.append(f"\n--- Sheet: {s} (head) ---\n{snippet}")
            except Exception as e:
                parts.append(f"\n--- Sheet: {s} --- [read error: {e}]")
        return "\n".join(parts)
    except Exception as e:
        return f"[XLSX extraction error: {e}]"

def extract_text_from_image_textract(bytes_data: bytes, max_chars: int = 15000) -> str:
    if not boto3:
        return "[Textract unavailable: install boto3]"
    try:
        region = os.getenv("AWS_DEFAULT_REGION") or "us-east-1"
        client = boto3.client("textract", region_name=region)
        if len(bytes_data) > 5 * 1024 * 1024:
            return "[Image too large for synchronous Textract (~5MB). Use S3 + async Textract.]"
        resp = client.detect_document_text(Document={"Bytes": bytes_data})
        lines = [b["Text"] for b in resp.get("Blocks", []) if b.get("BlockType") == "LINE" and "Text" in b]
        text = "\n".join(lines).strip()
        return text[:max_chars] if text else "[Textract produced no text]"
    except (BotoCoreError, ClientError) as e:
        return f"[Textract error: {e}]"
    except Exception as e:
        return f"[Unexpected Textract error: {e}]"

def summarize_file(uploaded_file) -> dict:
    name = base_name(uploaded_file.name)
    ext = name.split(".")[-1].lower()
    b = safe_read_bytes(uploaded_file)

    if ext == "pdf":
        summary = extract_text_from_pdf(b); locator = "p.1"
    elif ext == "docx":
        summary = extract_text_from_docx(b); locator = "Document"
    elif ext in ("xlsx", "xls"):
        summary = extract_summary_from_xlsx(b); locator = "FirstSheet"
    elif ext in ("csv", "txt", "log", "json"):
        try:
            txt = b.decode(errors="ignore"); summary = txt[:15000]
        except Exception:
            summary = "[Text decode error]"
        locator = "Text"
    elif ext in ("png", "jpg", "jpeg", "tif", "tiff"):
        summary = extract_text_from_image_textract(b); locator = "Image (Textract)"
    else:
        summary = "[Unsupported file type preview—bytes attached]"; locator = "File"

    return {
        "name": name,
        "ext": ext,
        "summary_text": summary,
        "locator_hint": locator,
        "raw_bytes_len": len(b),
    }

def resolve_path(p: str) -> str:
    try:
        if p and os.path.isabs(p) and os.path.exists(p):
            return p
        if p and os.path.exists(p):
            return p
        alt = os.path.basename(p)
        if os.path.exists(alt):
            return alt
    except Exception:
        pass
    return p

def load_text_file(path: str) -> str:
    rp = resolve_path(path)
    try:
        with open(rp, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"[ERROR loading prompt at {rp}: {e}]"

def load_and_validate_mapping(uploaded_control_file, expected_sample_size: int):
    if not pd:
        raise RuntimeError("pandas is required to read mapping Excel. Please install pandas/openpyxl.")
    raw = safe_read_bytes(uploaded_control_file)
    try:
        df = pd.read_excel(io.BytesIO(raw))
    except Exception as e:
        raise RuntimeError(f"Failed to read mapping Excel: {e}")

    original_cols = list(df.columns)
    norm_map = {c: c.lower().strip() for c in original_cols}
    df.columns = [norm_map[c] for c in original_cols]

    if "samplenbr" not in df.columns:
        raise RuntimeError(f"Missing required column 'SampleNbr'. Found: {original_cols}")
    fn_col = None
    for cand in ["file_names", "file name", "filenames", "file-names"]:
        if cand in df.columns:
            fn_col = cand
            break
    if not fn_col:
        raise RuntimeError(f"Missing required column 'file_names'. Found: {original_cols}")
    if fn_col != "file_names":
        df.rename(columns={fn_col: "file_names"}, inplace=True)

    has_number = "number" in df.columns
    keep_cols = ["samplenbr", "file_names"] + (["number"] if has_number else [])
    df = df[keep_cols].copy()

    df["file_names"] = df["file_names"].astype(str).str.strip()
    df = df[df["file_names"] != ""]
    df["samplenbr"] = pd.to_numeric(df["samplenbr"], errors="coerce").astype("Int64")

    row_count = int(len(df))
    if row_count != int(expected_sample_size):
        raise RuntimeError(f"Sample size mismatch: selected={expected_sample_size}, mapping rows={row_count}.")

    def _split_list(s):
        return [p.strip() for p in str(s).split(",") if p.strip()]
    df["file_names"] = df["file_names"].apply(_split_list)

    mapping_rows = []
    for _, r in df.iterrows():
        row = {
            "SampleNbr": int(r["samplenbr"]) if pd.notna(r["samplenbr"]) else None,
            "file_names": r["file_names"],
        }
        if has_number:
            row["Number"] = str(r["number"]) if pd.notna(r["number"]) else ""
        mapping_rows.append(row)

    return mapping_rows, row_count, original_cols

def build_evidence_index(mapping_rows):
    idx = {}
    for row in mapping_rows:
        sn = row.get("SampleNbr")
        for fname in row.get("file_names", []):
            if not fname:
                continue
            idx[base_name(fname).lower()] = sn
    return idx

# --- Robust JSON helpers ---
def _loads_if_array(txt: str):
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, list) else None
    except Exception:
        return None

def _loads_if_object(txt: str):
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None

def _extract_codefence_array(txt: str):
    m = re.search(r"```json\s*(\[.*?\])\s*```", txt, re.DOTALL | re.IGNORECASE)
    if m:
        return _loads_if_array(m.group(1))
    m2 = re.search(r"```\s*(\[.*?\])\s*```", txt, re.DOTALL)
    if m2:
        return _loads_if_array(m2.group(1))
    return None

def _extract_bracket_balanced_array(txt: str):
    start = txt.find('[')
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(txt)):
        ch = txt[i]
        if ch == '[':
            depth += 1
        elif ch == ']':
            depth -= 1
            if depth == 0:
                candidate = txt[start:i+1]
                arr = _loads_if_array(candidate)
                if arr is not None:
                    return arr
                break
    return None

def parse_json_best_effort(txt: str, allow_object_items: bool = True):
    # 1) direct
    arr = _loads_if_array(txt)
    if arr is not None:
        return arr, False
    # 2) code fence
    arr = _extract_codefence_array(txt)
    if arr is not None:
        return arr, True
    # 3) balanced array
    arr = _extract_bracket_balanced_array(txt)
    if arr is not None:
        return arr, True
    # 4) object with items
    if allow_object_items:
        obj = _loads_if_object(txt)
        if isinstance(obj, dict):
            items = obj.get("items")
            if isinstance(items, list):
                return items, True
    return None, True

def synthesize_minimal_er(mapping_rows, all_file_summaries):
    by_name = {base_name(f["name"]).lower(): f for f in all_file_summaries}
    ER = []
    for row in mapping_rows:
        sid = str(row["SampleNbr"])
        for fname in row["file_names"]:
            key = base_name(fname).lower()
            summ = by_name.get(key)
            ER.append({
                "sample_id": sid,
                "file_name": base_name(fname),
                "ext": (summ or {}).get("ext"),
                "summary_text": (summ or {}).get("summary_text", "")[:2000],
                "locator_hint": (summ or {}).get("locator_hint"),
                "notes": "Fallback ER item (prompt parsing failed)"
            })
    return ER

# =========================
# Screenshot utilities
# =========================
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
    try:
        import base64
        b = io.BytesIO()
        img.save(b, format="PNG")
        b64 = base64.b64encode(b.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return ""

def _make_text_image(title: str, body: str, width: int = 1200, padding: int = 24) -> Optional[Any]:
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
                f"""
                <figure style="margin:10px 0;">
                  <img src="{data_uri}" alt="{ihtml.escape(caption)}" style="width:100%;max-width:1200px;border:1px solid #ddd;border-radius:8px;">
                  <figcaption style="font-size:12px;color:#555;margin-top:4px;">{ihtml.escape(caption)}</figcaption>
                </figure>
                """
            )

    if not blocks:
        return ""

    return (
        "<div class='section-title'>Evidence Screenshot(s)</div>"
        + "".join(blocks)
    )

# =========================
# UI
# =========================
st.set_page_config(page_title="ITGC Testing Automation", layout="wide")
st.title("ITGC Testing Automation")

# --- SIDEBAR ---
st.sidebar.title("🛡️ ITGC Automation AI")
st.sidebar.markdown("<hr style='margin-top: 5px; margin-bottom: 5px;'>", unsafe_allow_html=True)

# Control Selection (both options)
st.sidebar.subheader("Control Selection")
control_options = ["Select a control", "User Access Management", "Standard Change Process"]
selected_control = st.sidebar.selectbox("Select a control:", control_options, index=0)
log_event(f"Control selected: {selected_control}")

st.sidebar.markdown("<hr style='margin-top: 5px; margin-bottom: 5px;'>", unsafe_allow_html=True)

# Sample Size
st.sidebar.subheader("Sampling")
sample_size = st.sidebar.selectbox("Sample Size", list(range(1, 501)), index=0)
log_event(f"Sample size selected: {sample_size}")

st.sidebar.markdown("<hr style='margin-top: 5px; margin-bottom: 5px;'>", unsafe_allow_html=True)

# Control Objective
st.sidebar.subheader("Control Objective")
if selected_control == "User Access Management":
    st.sidebar.write(CONTROL_DETAILS[0]["description"])
elif selected_control == "Standard Change Process":
    st.sidebar.write("TBD")
else:
    st.sidebar.write("")

st.sidebar.markdown("<hr style='margin-top: 5px; margin-bottom: 5px;'>", unsafe_allow_html=True)

# Test Steps (visible)
st.sidebar.subheader("Test Steps")
if selected_control == "User Access Management":
    steps = [
        "Each new user request was documented with SN ticket",
        "Each new user request was routed and approved by appropriate authority",
        "Ensure role owner approval date < account creation date",
        "Granted access matches approved/requested access",
    ]
    for i, step in enumerate(steps, 1):
        st.sidebar.markdown(f"**{i}.** {step}")
elif selected_control == "Standard Change Process":
    st.sidebar.write("TBD")
else:
    st.sidebar.write("")

st.sidebar.markdown("<hr style='margin-top: 5px; margin-bottom: 5px;'>", unsafe_allow_html=True)

# Upload Mapping Sheet (Excel)
st.sidebar.subheader("📂 Upload Mapping Sheet (Excel)")
uploaded_control_file = st.sidebar.file_uploader(
    "",
    type=["xlsx", "xls"],
    key="control_mapping"
)
if uploaded_control_file:
    log_event(f"Mapping sheet uploaded: {uploaded_control_file.name}")
    st.sidebar.success(f"Uploaded: {uploaded_control_file.name}")
else:
    st.sidebar.info("Upload Excel with: SampleNbr, Number (optional), file_names")

st.sidebar.markdown("<hr style='margin-top: 5px; margin-bottom: 5px;'>", unsafe_allow_html=True)

# Upload Evidence Files
st.sidebar.subheader("📑 Upload Evidence Files (all samples)")
uploaded_evidence_files = st.sidebar.file_uploader(
    "",
    type=["xlsx", "png", "pdf", "docx", "csv", "txt", "log", "json", "jpg", "jpeg", "tif", "tiff"],
    accept_multiple_files=True,
    key="evidence"
)
if uploaded_evidence_files:
    st.sidebar.success(f"{len(uploaded_evidence_files)} evidence file(s) uploaded.")
    for f in uploaded_evidence_files:
        log_event(f"Evidence file uploaded: {f.name}")

# =========================
# MAIN
# =========================
st.markdown("")
st.caption(
    "Click **Run Evidence ➜ Testing** to execute the full pipeline. The app will: "
    "1: validate and parse the mapping sheet, 2: summarize uploaded artifacts, 3: build the Evidence Register with the first prompt, "
    "and 4: iterate per sample with the second prompt to produce test step results."
)

# Tabs
er_tab, testing_tab = st.tabs(["Evidence Register", "Per-Sample Testing Results"])

# Progress section at bottom
st.markdown("---")
progress_container = st.container()
with progress_container:
    st.markdown("### Progress")
    progress_bar = st.progress(0)
    status_text = st.empty()

# Load prompts up-front
def _load_text_file_pathonly(path: str) -> str:
    rp = path
    try:
        with open(rp, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"[ERROR loading prompt at {rp}: {e}]"

evidence_system_prompt = _load_text_file_pathonly(EVIDENCE_PROMPT_PATH)
workpaper_system_prompt = _load_text_file_pathonly(WORKPAPER_PROMPT_PATH)

btn = st.button("🚀 Run Evidence ➜ Testing", type="primary", use_container_width=True)

if btn:
    # Guards
    if selected_control == "Select a control":
        st.error("Please choose a control.")
        st.stop()
    if not uploaded_control_file:
        st.error("Please upload the mapping Excel (SampleNbr / Number / file_names).")
        st.stop()
    if not uploaded_evidence_files:
        st.error("Please upload at least one evidence file.")
        st.stop()

    if evidence_system_prompt.startswith("[ERROR"):
        st.error(f"Could not load Prompt 1: {EVIDENCE_PROMPT_PATH}")
        st.stop()
    if workpaper_system_prompt.startswith("[ERROR"):
        st.error(f"Could not load Prompt 2: {WORKPAPER_PROMPT_PATH}")
        st.stop()

    # Progress state
    progress = {"cur": 0, "total": 100}
    def bump(step_desc: str, add: int = 1):
        progress["cur"] += add
        pct = int(progress["cur"] * 100 / max(1, progress["total"]))
        progress_bar.progress(min(max(pct, 0), 100))
        status_text.info(step_desc)

    # 1) Mapping & validation
    status_text.info("Validating mapping sheet and sample size …")
    try:
        mapping_rows, row_count, mapping_columns = load_and_validate_mapping(
            uploaded_control_file, expected_sample_size=int(sample_size)
        )
    except Exception as e:
        st.error(str(e))
        st.stop()

    progress["cur"] = 0
    progress["total"] = 1 + 1 + 1 + len(mapping_rows) + 1  # validate + summarize + ER + per-sample + finalize
    bump(f"Mapping validated. Rows: {row_count}. Preparing artifact summaries …")

    # Build filename index
    evidence_index_by_file = build_evidence_index(mapping_rows)

    # For screenshot rendering later, keep a lookup of raw bytes by file base name
    evidence_file_map: Dict[str, bytes] = {}
    for f in uploaded_evidence_files:
        try:
            evidence_file_map[base_name(f.name).lower()] = safe_read_bytes(f)
        except Exception:
            pass

    # 2) Summarize ALL evidence files (for ER stage)
    all_file_summaries = []
    for f in uploaded_evidence_files:
        try:
            summ = summarize_file(f)
            guess = evidence_index_by_file.get(base_name(f.name).lower())
            if guess is not None:
                summ["guessed_sample_nbr"] = int(guess)
            all_file_summaries.append(summ)
        except Exception as e:
            all_file_summaries.append({
                "name": base_name(f.name),
                "ext": "unknown",
                "summary_text": f"[Error summarizing: {e}]",
                "locator_hint": "",
                "raw_bytes_len": 0
            })
    bump("Artifacts summarized. Building Evidence Register …")

    # 3) Evidence Register call
    er_payload = {
        "context": {
            "run_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "control_id": CONTROL_DETAILS[0]["id"],
            "control_name": selected_control,
            "sample_size": int(sample_size),
            "mapping_meta": {
                "file_name": base_name(uploaded_control_file.name),
                "row_count": row_count,
                "columns": mapping_columns
            }
        },
        "mapping_sheet": mapping_rows,
        "files": all_file_summaries
    }

    # OpenAI init
    try:
        from openai import OpenAI
    except Exception:
        st.error("openai package is not installed. Please install `openai`.")
        st.stop()

    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        st.error("OPENAI_API_KEY is not set. Add it to your environment or .env.")
        st.stop()

    client = OpenAI(api_key=api_key)
    model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    ER = None
    er_raw = None
    er_fallback_used = False
    try:
        chat_er = client.chat.completions.create(
            model=model_name,
            temperature=0.1,
            messages=[
                {"role": "system", "content": evidence_system_prompt},
                {"role": "user", "content": json.dumps(er_payload, ensure_ascii=False)}
            ]
        )
        er_raw = chat_er.choices[0].message.content.strip()
        ER, used_fallback = parse_json_best_effort(er_raw, allow_object_items=True)
        if ER is None:
            ER = synthesize_minimal_er(mapping_rows, all_file_summaries)
            er_fallback_used = True
        else:
            er_fallback_used = used_fallback
    except Exception as e:
        ER = synthesize_minimal_er(mapping_rows, all_file_summaries)
        er_fallback_used = True
        er_raw = f"[OpenAI error building ER: {e}]"

    bump("Evidence Register generated. Rendering and downloading …")

    # -------------------------------
    # EVIDENCE REGISTER TAB CONTENT
    # -------------------------------
    with er_tab:
        # Case-insensitive getter for dict keys
        def _get_ci(d: dict, key_lower: str, default=None):
            for k, v in d.items():
                if k.lower() == key_lower:
                    return v
            return default

        # Parse File Name from "Source": "<file>#<locator>"
        def _extract_file_name_from_source(ev: dict) -> str:
            src = _get_ci(ev, "source", None)
            if isinstance(src, str) and src.strip():
                base = src.split("#", 1)[0].strip()
                return base_name(base)
            srcs = _get_ci(ev, "sources", None)
            if isinstance(srcs, str) and srcs.strip():
                return base_name(srcs.strip())
            if isinstance(srcs, list) and srcs:
                first = srcs[0]
                if isinstance(first, str):
                    return base_name(first.strip())
                if isinstance(first, dict):
                    for key in ["file_name", "filename", "name", "path", "uri", "url"]:
                        val = _get_ci(first, key, None)
                        if isinstance(val, str) and val.strip():
                            return base_name(val.strip())
            fn = _get_ci(ev, "file_name", None)
            if isinstance(fn, str) and fn.strip():
                return base_name(fn.strip())
            loc = _get_ci(ev, "locator_hint", None)
            if isinstance(loc, str) and loc.strip():
                return base_name(loc.strip())
            return ""

        def _extract_summary_of_evidence(ev: dict):
            summ = _get_ci(ev, "summary_of_evidence", None)
            if summ is None:
                summ = _get_ci(ev, "summary_text", "")
            if isinstance(summ, str):
                return summ
            try:
                return json.dumps(summ, ensure_ascii=False)
            except Exception:
                return str(summ)

        headers = ["Evidence ID", "Sample ID", "File Name", "Summary of Evidence"]
        rows_for_table = []
        for i, ev in enumerate(ER, start=1):
            rows_for_table.append({
                "Evidence ID": ev.get("evidence_id", i),
                "Sample ID": ev.get("sample_id", ""),
                "File Name": _extract_file_name_from_source(ev),
                "Summary of Evidence": _extract_summary_of_evidence(ev),
            })

        table_css = """
        <style>
          table.wrap-table {width: 100%; border-collapse: collapse; table-layout: fixed;}
          table.wrap-table th, table.wrap-table td {
            text-align: left;
            vertical-align: top;
            padding: 6px 8px;
            border-bottom: 1px solid #eee;
            white-space: normal !important;
            word-break: break-word;
            overflow-wrap: anywhere;
          }
          table.wrap-table th { border-bottom: 1px solid #ddd; }
          table.wrap-table colgroup col.col-evid { width: 12%; }
          table.wrap-table colgroup col.col-sample { width: 12%; }
          table.wrap-table colgroup col.col-file { width: 24%; }
          table.wrap-table colgroup col.col-summary { width: 52%; }
        </style>
        """

        html_parts = [table_css]
        html_parts.append("<table class='wrap-table'>")
        html_parts.append(
            "<colgroup>"
            "<col class='col-evid' />"
            "<col class='col-sample' />"
            "<col class='col-file' />"
            "<col class='col-summary' />"
            "</colgroup>"
        )

        html_parts.append("<thead><tr>")
        for h in headers:
            html_parts.append(f"<th>{ihtml.escape(h)}</th>")
        html_parts.append("</tr></thead>")

        html_parts.append("<tbody>")
        for row in rows_for_table:
            html_parts.append("<tr>")
            for h in headers:
                cell = "" if row.get(h) is None else str(row.get(h))
                html_parts.append(f"<td>{ihtml.escape(cell)}</td>")
            html_parts.append("</tr>")
        html_parts.append("</tbody></table>")

        st.markdown("".join(html_parts), unsafe_allow_html=True)

        st.markdown("**Parsed Evidence Register (debug):**")
        st.code(json.dumps(ER, indent=2, ensure_ascii=False), language="json")

        er_fname = f"evidence_register_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json"
        st.download_button(
            "💾 Download Evidence Register",
            data=json.dumps(ER, indent=2, ensure_ascii=False),
            file_name=er_fname,
            mime="application/json",
            use_container_width=True
        )

    # 4) Per-sample testing (Prompt 2)
    combined_results = []

    # Build sample -> evidence items (ER should have sample_id; infer if missing)
    ev_by_sample = {}
    for ev in ER:
        sid = str(ev.get("sample_id", "")).strip()
        if not sid:
            fn = base_name(ev.get("file_name", "")).lower()
            sid_guess = evidence_index_by_file.get(fn, None)
            if sid_guess is not None:
                sid = str(sid_guess)
        ev_by_sample.setdefault(sid, []).append(ev)

    sample_outputs = {}
    sample_downloads = {}

    for row in mapping_rows:
        sample_nbr = row["SampleNbr"]
        sid = str(sample_nbr)
        sample_ev = ev_by_sample.get(sid, [])

        bump(f"Running testing prompt for Sample {sid} …")

        testing_payload = {
            "context": {
                "run_date": datetime.utcnow().strftime("%Y-%m-%d"),
                "control_id": CONTROL_DETAILS[0]["id"],
                "control_name": selected_control,
                "sample_id": sid,
                "evidence_register_version": er_fname
            },
            "Control_Details": CONTROL_DETAILS,
            "Test_Plan_Descriptions": TEST_PLAN_DESCRIPTIONS,
            "Evidence_Details": sample_ev
        }

        try:
            from openai import OpenAI
            client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

            chat_wp = client.chat.completions.create(
                model=model_name,
                temperature=0.1,
                messages=[
                    {"role": "system", "content": workpaper_system_prompt},
                    {"role": "user", "content": json.dumps(testing_payload, ensure_ascii=False)}
                ]
            )
            wp_text = chat_wp.choices[0].message.content.strip()

            parsed_obj = None
            try:
                tmp = json.loads(wp_text)
                if isinstance(tmp, dict) and "steps" in tmp:
                    parsed_obj = tmp
            except Exception:
                parsed_obj = None

            if parsed_obj is None:
                steps_arr, _ = parse_json_best_effort(wp_text, allow_object_items=True)
                if isinstance(steps_arr, list):
                    parsed_obj = {
                        "control_description": CONTROL_DETAILS[0]["description"] if CONTROL_DETAILS and CONTROL_DETAILS[0].get("description") else "",
                        "steps": steps_arr
                    }
                else:
                    parsed_obj = {
                        "control_description": CONTROL_DETAILS[0]["description"] if CONTROL_DETAILS and CONTROL_DETAILS[0].get("description") else "",
                        "steps": []
                    }

            if isinstance(parsed_obj.get("steps"), list):
                combined_results.extend(parsed_obj["steps"])

            sample_outputs[sid] = {
                "control_description": parsed_obj.get("control_description", ""),
                "steps": parsed_obj.get("steps", []),
                "raw": wp_text
            }
            sample_downloads[sid] = json.dumps(parsed_obj, indent=2, ensure_ascii=False).encode("utf-8")

        except Exception as e:
            sample_outputs[sid] = {
                "control_description": CONTROL_DETAILS[0]["description"] if CONTROL_DETAILS and CONTROL_DETAILS[0].get("description") else "",
                "steps": [],
                "raw": f"[Workpaper/testing prompt failed for Sample {sid}: {e}]"
            }
            sample_downloads[sid] = json.dumps(sample_outputs[sid], indent=2, ensure_ascii=False).encode("utf-8")

    with testing_tab:
        if not sample_outputs:
            st.info("No per-sample results to display.")
        else:
            step_order_map = {str(tp.get("step_id", "")).strip(): i for i, tp in enumerate(TEST_PLAN_DESCRIPTIONS)}
            all_steps = {}
            for sid, out in sample_outputs.items():
                for step in (out.get("steps") or []):
                    sid_text = str(step.get("step_id", "")).strip()
                    desc_text = str(step.get("test_step_description", "")).strip()
                    key = (sid_text, desc_text)
                    base_ord = step_order_map.get(sid_text, 10_000)
                    if key not in all_steps:
                        all_steps[key] = base_ord
                    else:
                        all_steps[key] = min(all_steps[key], base_ord)

            sorted_steps = sorted(all_steps.keys(), key=lambda k: (all_steps[k], k[0], k[1]))
            sample_ids_order = list(sample_outputs.keys())

            tab_labels = ["Summary"] + [f"Sample {sid}" for sid in sample_ids_order]
            tabs = st.tabs(tab_labels)

            with tabs[0]:
                summary_css = """
                <style>
                  table.summary-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
                  table.summary-table th, table.summary-table td {
                    text-align: left; vertical-align: top; padding: 6px 8px; border-bottom: 1px solid #eee;
                    white-space: normal !important; word-break: break-word; overflow-wrap: anywhere;
                  }
                  table.summary-table thead th { border-bottom: 1px solid #ddd; }
                  table.summary-table colgroup col.col-id { width: 14%; }
                  table.summary-table colgroup col.col-desc { width: 46%; }
                  .summary-title { font-weight: 700; margin: 6px 0 10px 0; }
                </style>
                """
                st.markdown(summary_css, unsafe_allow_html=True)

                html = []
                html.append("<div class='summary-title'>Summary of Results (all steps × all samples)</div>")
                html.append("<table class='summary-table'>")
                html.append("<colgroup>")
                html.append("<col class='col-id' />")
                html.append("<col class='col-desc' />")
                for _ in sample_ids_order:
                    html.append("<col />")
                html.append("</colgroup>")

                html.append("<thead><tr>")
                html.append(f"<th>{ihtml.escape('Test Step ID')}</th>")
                html.append(f"<th>{ihtml.escape('Test Step Description')}</th>")
                for sid in sample_ids_order:
                    html.append(f"<th>{ihtml.escape('Sample ' + str(sid))}</th>")
                html.append("</tr></thead>")

                html.append("<tbody>")
                for (step_id, step_desc) in sorted_steps:
                    html.append("<tr>")
                    html.append(f"<td>{ihtml.escape(step_id)}</td>")
                    html.append(f"<td>{ihtml.escape(step_desc)}</td>")
                    for sid in sample_ids_order:
                        out = sample_outputs.get(sid, {})
                        steps_list = out.get("steps") or []
                        match = None
                        for stp in steps_list:
                            sid_text = str(stp.get("step_id", "")).strip()
                            desc_text = str(stp.get("test_step_description", "")).strip()
                            if sid_text == step_id and desc_text == step_desc:
                                match = stp
                                break
                        result_val = "" if not match else str(match.get("result", "") or "")
                        html.append(f"<td>{ihtml.escape(result_val)}</td>")
                    html.append("</tr>")
                html.append("</tbody></table>")

                st.markdown("".join(html), unsafe_allow_html=True)

            two_col_css = """
            <style>
              table.kv-table {width: 100%; border-collapse: collapse; table-layout: fixed; margin-bottom: 14px;}
              table.kv-table th, table.kv-table td {
                text-align: left; vertical-align: top; padding: 6px 8px; border-bottom: 1px solid #eee;
                white-space: normal !important; word-break: break-word; overflow-wrap: anywhere;
              }
              table.kv-table th { background: #fafafa; font-weight: 600; width: 25%; }
              table.kv-table td { width: 75%; }
              .section-title { font-weight: 700; margin: 8px 0 6px 0; }
              .step-title { margin: 18px 0 8px 0; font-weight: 700; }
            </style>
            """
            for idx, sid in enumerate(sample_ids_order, start=1):
                with tabs[idx]:
                    out = sample_outputs[sid]
                    ctrl_desc = out.get("control_description", "") or ""
                    steps = out.get("steps", [])

                    st.markdown(two_col_css, unsafe_allow_html=True)

                    ctrl_html = [
                        "<div class='section-title'>Control Description</div>",
                        "<table class='kv-table'>",
                        "<tr><th>Control Description</th><td>{}</td></tr>".format(ihtml.escape(str(ctrl_desc))),
                        "</table>"
                    ]
                    st.markdown("".join(ctrl_html), unsafe_allow_html=True)

                    if steps:
                        for step in steps:
                            step_id = step.get("step_id", "")
                            test_desc = step.get("test_step_description", "")
                            result = step.get("result", "")
                            write_up = step.get("write_up", "")
                            justification = step.get("Justification", "")
                            exec_sources = step.get("execution_sources", []) or step.get("execution_source", [])
                            if isinstance(exec_sources, list):
                                src_join = "; ".join([str(s) for s in exec_sources])
                            else:
                                src_join = str(exec_sources)
                            observation = step.get("observation", "")
                            assoc_ids = step.get("associated_evidence_ids", [])
                            tested_attrs = step.get("tested_attributes", [])
                            obs_desc = step.get("observation_description", "")
                            obs_reason = step.get("observation_reasoning", "")
                            obs_sources = step.get("observation_sources", [])

                            # Build screenshots block (now supports PDFs & your fields)
                            screenshots_html = render_screenshots_html_for_step(step, evidence_file_map)

                            rows = [
                                ("Test Step ID", step_id),
                                ("Test Step Description", test_desc),
                                ("Test Step Result", result),
                                ("Test Step Writeup", write_up),
                                ("Justification", justification),
                                ("Source Evidence", src_join),
                                ("Associated Evidence IDs", ", ".join(assoc_ids) if isinstance(assoc_ids, list) else str(assoc_ids)),
                                ("Tested Attributes", "; ".join(tested_attrs) if isinstance(tested_attrs, list) else str(tested_attrs)),
                                ("Observation", observation),
                                ("Observation Description", obs_desc),
                                ("Observation Reasoning", obs_reason),
                                ("Observation Sources", ", ".join(obs_sources) if isinstance(obs_sources, list) else str(obs_sources)),
                            ]

                            tbl = ["<div class='step-title'>Test Step</div>", "<table class='kv-table'>"]
                            for k, v in rows:
                                v_str = "" if v is None else str(v)
                                tbl.append(f"<tr><th>{ihtml.escape(k)}</th><td>{ihtml.escape(v_str)}</td></tr>")

                            if screenshots_html:
                                tbl.append("<tr><th>Evidence Screenshot(s)</th><td>")
                                tbl.append(screenshots_html)
                                tbl.append("</td></tr>")

                            tbl.append("</table>")
                            st.markdown("".join(tbl), unsafe_allow_html=True)

                        st.download_button(
                            f"💾 Download Sample {sid} Results (JSON)",
                            data=sample_downloads[sid],
                            file_name=f"workpaper_sample_{sid}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json",
                            mime="application/json",
                            use_container_width=True
                        )
                    else:
                        st.warning("This sample returned no structured steps. Raw model output shown below.")
                        st.code(out.get("raw", ""), language="json")

        if combined_results:
            combined_name = f"workpaper_all_samples_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json"
            st.subheader("All Samples – Combined (Steps Only)")
            st.code(json.dumps(combined_results, indent=2, ensure_ascii=False), language="json")
            st.download_button(
                "💾 Download All Samples (Combined)",
                data=json.dumps(combined_results, indent=2, ensure_ascii=False),
                file_name=combined_name,
                mime="application/json",
                use_container_width=True
            )

    progress_bar.progress(100)
    status_text.success("Completed: Evidence Register built and per-sample testing executed.")
