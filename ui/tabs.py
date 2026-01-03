"""
Tab rendering components for Evidence Register and Testing Results.
"""
import streamlit as st
import json
import html as ihtml
from datetime import datetime
from typing import Dict, List, Any
import io

try:
    import pandas as pd
except Exception:
    pd = None

from config import TEST_PLAN_DESCRIPTIONS, CONTROL_DETAILS
from services.screenshots import render_screenshots_html_for_step
from utils.helpers import base_name


def _get_ci(d: dict, key_lower: str, default=None):
    """Case-insensitive getter for dict keys."""
    for k, v in d.items():
        if k.lower() == key_lower:
            return v
    return default


def _extract_file_name_from_source(ev: dict) -> str:
    """Parse File Name from 'Source': '<file>#<locator>'."""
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
    """Extract summary of evidence from evidence dict."""
    summ = _get_ci(ev, "summary_of_evidence", None)
    if summ is None:
        summ = _get_ci(ev, "summary_text", "")
    if isinstance(summ, str):
        return summ
    try:
        return json.dumps(summ, ensure_ascii=False)
    except Exception:
        return str(summ)


def render_evidence_register_tab(ER: List[Dict]):
    """Render the Evidence Register tab."""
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
    
    return er_fname


def _export_testing_results_to_excel(
    sample_outputs: Dict[str, Dict],
    sample_ids_order: List[str],
    sorted_steps: List[tuple]
) -> bytes:
    """Convert testing results to Excel format."""
    if not pd:
        raise RuntimeError("pandas is required for Excel export. Please install pandas/openpyxl.")
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        # Summary sheet
        summary_data = []
        for (step_id, step_desc) in sorted_steps:
            row = {
                "Test Step ID": step_id,
                "Test Step Description": step_desc
            }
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
                row[f"Sample {sid} Result"] = result_val
            summary_data.append(row)
        
        df_summary = pd.DataFrame(summary_data)
        df_summary.to_excel(writer, sheet_name="Summary", index=False)
        
        # Detailed sheets for each sample
        for sid in sample_ids_order:
            out = sample_outputs.get(sid, {})
            steps = out.get("steps", [])
            detailed_data = []
            
            for step in steps:
                row = {
                    "Test Step ID": step.get("step_id", ""),
                    "Test Step Description": step.get("test_step_description", ""),
                    "Test Step Result": step.get("result", ""),
                    "Test Step Writeup": step.get("write_up", ""),
                    "Justification": step.get("Justification", ""),
                    "Source Evidence": "; ".join(step.get("execution_sources", [])) if isinstance(step.get("execution_sources"), list) else str(step.get("execution_sources", step.get("execution_source", ""))),
                    "Associated Evidence IDs": ", ".join(step.get("associated_evidence_ids", [])) if isinstance(step.get("associated_evidence_ids"), list) else str(step.get("associated_evidence_ids", "")),
                    "Tested Attributes": "; ".join(step.get("tested_attributes", [])) if isinstance(step.get("tested_attributes"), list) else str(step.get("tested_attributes", "")),
                    "Observation": step.get("observation", ""),
                    "Observation Description": step.get("observation_description", ""),
                    "Observation Reasoning": step.get("observation_reasoning", ""),
                    "Observation Sources": ", ".join(step.get("observation_sources", [])) if isinstance(step.get("observation_sources"), list) else str(step.get("observation_sources", "")),
                }
                detailed_data.append(row)
            
            if detailed_data:
                df_detail = pd.DataFrame(detailed_data)
                df_detail.to_excel(writer, sheet_name=f"Sample {sid}", index=False)
            else:
                # Create empty sheet with headers if no steps
                df_empty = pd.DataFrame([{
                    "Test Step ID": "",
                    "Test Step Description": "",
                    "Test Step Result": "",
                    "Test Step Writeup": "",
                    "Justification": "",
                    "Source Evidence": "",
                    "Associated Evidence IDs": "",
                    "Tested Attributes": "",
                    "Observation": "",
                    "Observation Description": "",
                    "Observation Reasoning": "",
                    "Observation Sources": "",
                }])
                df_empty.to_excel(writer, sheet_name=f"Sample {sid}", index=False)
    
    output.seek(0)
    return output.getvalue()


def render_testing_results_tab(
    sample_outputs: Dict[str, Dict],
    sample_downloads: Dict[str, bytes],
    evidence_file_map: Dict[str, bytes],
    combined_results: List[Dict]
):
    """Render the Testing Results tab."""
    if not sample_outputs:
        st.info("No per-sample results to display.")
        return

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
        
        # Export to Excel button
        if pd:
            try:
                excel_data = _export_testing_results_to_excel(sample_outputs, sample_ids_order, sorted_steps)
                excel_filename = f"testing_results_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.xlsx"
                st.download_button(
                    "📊 Export Testing Results to Excel",
                    data=excel_data,
                    file_name=excel_filename,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="export_excel_summary"
                )
            except Exception as e:
                st.error(f"Failed to generate Excel export: {e}")
        else:
            st.warning("Excel export requires pandas and openpyxl. Please install: pip install pandas openpyxl")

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

