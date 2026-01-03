"""
Main Streamlit application for ITGC Testing Automation.
"""
import streamlit as st
import json
import re
from datetime import datetime
from typing import Dict, List

# Optional imports
try:
    from openai import OpenAI
except Exception:
    OpenAI = None

# Load .env (optional)
try:
    from dotenv import load_dotenv, find_dotenv
    load_dotenv(find_dotenv(), override=False)
except Exception:
    pass

from config import (
    CONTROL_DETAILS,
    TEST_PLAN_DESCRIPTIONS,
    log_event
)
from utils.file_processing import (
    safe_read_bytes,
    summarize_file,
    load_and_validate_mapping,
    build_evidence_index
)
from utils.helpers import base_name
from services.evidence_register import generate_evidence_register
from services.testing import run_per_sample_testing
from ui.sidebar import render_sidebar
from ui.tabs import render_evidence_register_tab, render_testing_results_tab

# =========================
# UI
# =========================
st.set_page_config(page_title="ITGC Testing Automation", layout="wide")
st.title("ITGC Testing Automation")

# Render sidebar
selected_control, sample_size, uploaded_control_file, uploaded_evidence_files = render_sidebar()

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
    try:
        ER, er_raw, er_fallback_used = generate_evidence_register(
            selected_control=selected_control,
            sample_size=sample_size,
            mapping_rows=mapping_rows,
            all_file_summaries=all_file_summaries,
            mapping_columns=mapping_columns,
            uploaded_control_file_name=uploaded_control_file.name
        )
    except RuntimeError as e:
        st.error(str(e))
        st.stop()

    bump("Evidence Register generated. Rendering and downloading …")

    # -------------------------------
    # EVIDENCE REGISTER TAB CONTENT
    # -------------------------------
    with er_tab:
        er_fname = render_evidence_register_tab(ER)

    # 4) Per-sample testing (Prompt 2)
    combined_results = []

    # Helper function to normalize sample IDs (handles "S-00001" -> "1", "1" -> "1")
    def normalize_sample_id(sid_str: str) -> str:
        """Normalize sample ID to numeric string for matching."""
        if not sid_str:
            return ""
        sid_str = str(sid_str).strip()
        # Extract numeric part from formats like "S-00001", "S-1", "00001", etc.
        match = re.search(r'(\d+)', sid_str)
        if match:
            return str(int(match.group(1)))  # Remove leading zeros
        return sid_str
    
    # Build a reverse mapping: normalized sample ID -> list of possible formats
    sample_id_variants = {}
    for row in mapping_rows:
        sample_nbr = row["SampleNbr"]
        normalized = normalize_sample_id(str(sample_nbr))
        if normalized not in sample_id_variants:
            sample_id_variants[normalized] = []
        sample_id_variants[normalized].append(str(sample_nbr))
        sample_id_variants[normalized].append(normalized)

    # Build sample -> evidence items (ER should have sample_id; infer if missing)
    ev_by_sample = {}
    unmapped_ev = []
    for ev in ER:
        sid = str(ev.get("sample_id", "")).strip()
        normalized_sid = normalize_sample_id(sid)
        
        # Try to match using normalized ID
        matched = False
        if normalized_sid and normalized_sid != "UNMAPPED":
            # Check if this normalized ID matches any mapping row
            if normalized_sid in sample_id_variants:
                # Use the normalized ID as the key
                ev_by_sample.setdefault(normalized_sid, []).append(ev)
                matched = True
        
        if not matched and (not sid or sid == "UNMAPPED"):
            # Try to infer from file_name field
            fn = base_name(ev.get("file_name", "")).lower()
            if not fn:
                # Try to extract from Source field (format: "filename#locator")
                source = ev.get("Source", ev.get("source", ""))
                if source:
                    fn = base_name(source.split("#")[0]).lower()
            if fn:
                sid_guess = evidence_index_by_file.get(fn, None)
                if sid_guess is not None:
                    normalized_guess = normalize_sample_id(str(sid_guess))
                    ev_by_sample.setdefault(normalized_guess, []).append(ev)
                    matched = True
        
        if not matched:
            unmapped_ev.append(ev)
    
    # Try to match unmapped evidence by checking all file names in mapping
    if unmapped_ev:
        for ev in unmapped_ev:
            # Try all possible file name fields
            possible_names = [
                ev.get("file_name", ""),
                ev.get("Source", "").split("#")[0] if ev.get("Source") else "",
                ev.get("source", "").split("#")[0] if ev.get("source") else "",
            ]
            for name in possible_names:
                if name:
                    fn = base_name(name).lower()
                    sid_guess = evidence_index_by_file.get(fn, None)
                    if sid_guess is not None:
                        normalized_guess = normalize_sample_id(str(sid_guess))
                        ev_by_sample.setdefault(normalized_guess, []).append(ev)
                        break

    sample_outputs = {}
    sample_downloads = {}

    # Debug: Show evidence mapping
    with st.expander("🔍 Debug: Evidence-to-Sample Mapping", expanded=False):
        st.write(f"**Total Evidence Register Items:** {len(ER)}")
        st.write(f"**Total Samples:** {len(mapping_rows)}")
        st.write(f"**Unmapped Evidence Items:** {len(unmapped_ev)}")
        
        # Show raw sample IDs from ER
        raw_sample_ids = set()
        for ev in ER:
            raw_sid = ev.get("sample_id", "")
            if raw_sid:
                raw_sample_ids.add(str(raw_sid))
        if raw_sample_ids:
            st.write(f"**Raw Sample IDs in ER:** {', '.join(sorted(raw_sample_ids))}")
        
        # Show normalized mapping
        st.write("**Evidence by Normalized Sample ID:**")
        for sid in sorted(ev_by_sample.keys(), key=lambda x: int(x) if x.isdigit() else 999):
            ev_list = ev_by_sample[sid]
            st.write(f"**Sample {sid} (normalized):** {len(ev_list)} evidence item(s)")
            for ev in ev_list:
                ev_id = ev.get("evidence_id", "N/A")
                raw_sid = ev.get("sample_id", "N/A")
                file_name = ev.get("file_name", ev.get("Source", "N/A"))
                st.write(f"  - {ev_id} (raw sample_id: {raw_sid}): {file_name}")
        
        if unmapped_ev:
            st.write("**Unmapped Evidence:**")
            for ev in unmapped_ev:
                ev_id = ev.get("evidence_id", "N/A")
                raw_sid = ev.get("sample_id", "N/A")
                file_name = ev.get("file_name", ev.get("Source", "N/A"))
                st.write(f"  - {ev_id} (sample_id: {raw_sid}): {file_name}")

    for row in mapping_rows:
        sample_nbr = row["SampleNbr"]
        sid = normalize_sample_id(str(sample_nbr))
        sample_ev = ev_by_sample.get(sid, [])
        
        # Warn if no evidence found for this sample
        if not sample_ev:
            st.warning(f"⚠️ No evidence found for Sample {sid}. Check that file names in mapping sheet match uploaded files. Expected files: {', '.join(row.get('file_names', []))}")

        bump(f"Running testing prompt for Sample {sid} ({len(sample_ev)} evidence items) …")

        try:
            result = run_per_sample_testing(
                selected_control=selected_control,
                sample_id=sid,
                sample_ev=sample_ev,
                er_fname=er_fname
            )
        except ValueError as e:
            st.error(str(e))
            st.stop()

        if isinstance(result.get("steps"), list):
            combined_results.extend(result["steps"])

        sample_outputs[sid] = result
        sample_downloads[sid] = json.dumps({
            "control_description": result.get("control_description", ""),
            "steps": result.get("steps", [])
        }, indent=2, ensure_ascii=False).encode("utf-8")

    with testing_tab:
        render_testing_results_tab(
            sample_outputs=sample_outputs,
            sample_downloads=sample_downloads,
            evidence_file_map=evidence_file_map,
            combined_results=combined_results
        )

    progress_bar.progress(100)
    status_text.success("Completed: Evidence Register built and per-sample testing executed.")

