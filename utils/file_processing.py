"""
File processing utilities for reading and extracting text from various file formats.
"""
import io
import os
from typing import Dict, List

# Optional extractors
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

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except Exception:
    boto3 = None

from .helpers import base_name


def safe_read_bytes(uploaded_file):
    """Safely read bytes from an uploaded file, resetting the file pointer."""
    try:
        return uploaded_file.read()
    finally:
        try:
            uploaded_file.seek(0)
        except Exception:
            pass


def extract_text_from_pdf(bytes_data: bytes, max_chars: int = 15000) -> str:
    """Extract text from a PDF file."""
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
    """Extract text from a DOCX file."""
    if not docx:
        return "[DOCX content omitted: python-docx not installed]"
    try:
        d = docx.Document(io.BytesIO(bytes_data))
        text = "\n".join(p.text for p in d.paragraphs)
        return text[:max_chars]
    except Exception as e:
        return f"[DOCX extraction error: {e}]"


def extract_summary_from_xlsx(bytes_data: bytes, max_rows: int = 10, max_sheets: int = 6) -> str:
    """Extract a summary from an XLSX file."""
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
    """Extract text from an image using AWS Textract."""
    if not boto3:
        print("Textract unavailable: install boto3")
        return "[Textract unavailable: install boto3]"
    try:
        #print("Extracting text from image using Textract")
        region = os.getenv("AWS_DEFAULT_REGION") or "us-east-1"
        client = boto3.client("textract", region_name=region)
        if len(bytes_data) > 5 * 1024 * 1024:
            return "[Image too large for synchronous Textract (~5MB). Use S3 + async Textract.]"
        resp = client.detect_document_text(Document={"Bytes": bytes_data})
        lines = [b["Text"] for b in resp.get("Blocks", []) if b.get("BlockType") == "LINE" and "Text" in b]
        text = "\n".join(lines).strip()
        return text[:max_chars] if text else "[Textract produced no text]"
    except (BotoCoreError, ClientError) as e:
        print("Textract error: ", e)
        return f"[Textract error: {e}]"
    except Exception as e:
        print("Unexpected Textract error: ", e)
        return f"[Unexpected Textract error: {e}]"


def summarize_file(uploaded_file) -> dict:
    """Summarize an uploaded file by extracting text based on file type."""
    name = base_name(uploaded_file.name)
    ext = name.split(".")[-1].lower()
    b = safe_read_bytes(uploaded_file)

    if ext == "pdf":
        summary = extract_text_from_pdf(b)
        locator = "p.1"
    elif ext == "docx":
        summary = extract_text_from_docx(b)
        locator = "Document"
    elif ext in ("xlsx", "xls"):
        summary = extract_summary_from_xlsx(b)
        locator = "FirstSheet"
    elif ext in ("csv", "txt", "log", "json"):
        try:
            txt = b.decode(errors="ignore")
            summary = txt[:15000]
        except Exception:
            summary = "[Text decode error]"
        locator = "Text"
    elif ext in ("png", "jpg", "jpeg", "tif", "tiff"):
        #print("Extracting text from image using Textract")
        summary = extract_text_from_image_textract(b)
        #print("Text extracted from image using Textract", summary)
        locator = "Image (Textract)"
    else:
        summary = "[Unsupported file type preview—bytes attached]"
        locator = "File"

    return {
        "name": name,
        "ext": ext,
        "summary_text": summary,
        "locator_hint": locator,
        "raw_bytes_len": len(b),
    }


def load_and_validate_mapping(uploaded_control_file, expected_sample_size: int):
    """Load and validate the mapping Excel file."""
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
    """Build an index mapping file names to sample numbers."""
    idx = {}
    for row in mapping_rows:
        sn = row.get("SampleNbr")
        for fname in row.get("file_names", []):
            if not fname:
                continue
            idx[base_name(fname).lower()] = sn
    return idx

