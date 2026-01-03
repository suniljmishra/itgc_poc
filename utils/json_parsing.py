"""
JSON parsing utilities for extracting structured data from AI responses.
"""
import json
import re
from typing import List, Dict, Any, Tuple, Optional

from .helpers import base_name


def _loads_if_array(txt: str):
    """Try to parse text as a JSON array."""
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, list) else None
    except Exception:
        return None


def _loads_if_object(txt: str):
    """Try to parse text as a JSON object."""
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _extract_codefence_array(txt: str):
    """Extract JSON array from code fences."""
    m = re.search(r"```json\s*(\[.*?\])\s*```", txt, re.DOTALL | re.IGNORECASE)
    if m:
        return _loads_if_array(m.group(1))
    m2 = re.search(r"```\s*(\[.*?\])\s*```", txt, re.DOTALL)
    if m2:
        return _loads_if_array(m2.group(1))
    return None


def _extract_bracket_balanced_array(txt: str):
    """Extract JSON array by finding balanced brackets."""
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


def parse_json_best_effort(txt: str, allow_object_items: bool = True) -> Tuple[Optional[List], bool]:
    """
    Parse JSON from text with best-effort extraction.
    Returns (parsed_array, used_fallback) tuple.
    """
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
    """Synthesize a minimal evidence register from mapping and file summaries."""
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

