"""
Per-sample testing service.
"""
from datetime import datetime
from typing import Dict, List, Any, Optional

from config import CONTROL_DETAILS, TEST_PLAN_DESCRIPTIONS, WORKPAPER_PROMPT_PATH
from services.ai_client import get_openai_client, get_model_name
from utils.json_parsing import parse_json_best_effort
from utils.helpers import load_text_file
import json


def run_per_sample_testing(
    selected_control: str,
    sample_id: str,
    sample_ev: List[Dict],
    er_fname: str
) -> Dict[str, Any]:
    """
    Run testing for a single sample.
    
    Returns:
        Dictionary with control_description, steps, and raw response
    """
    # Load prompt
    workpaper_system_prompt = load_text_file(WORKPAPER_PROMPT_PATH)
    if workpaper_system_prompt.startswith("[ERROR"):
        return {
            "control_description": CONTROL_DETAILS[0]["description"] if CONTROL_DETAILS and CONTROL_DETAILS[0].get("description") else "",
            "steps": [],
            "raw": f"[Could not load Prompt 2: {WORKPAPER_PROMPT_PATH}]"
        }

    # Normalize evidence structure to ensure required fields exist
    normalized_ev = []
    for ev in sample_ev:
        # Ensure evidence has required fields for the prompt
        norm_ev = {
            "evidence_id": ev.get("evidence_id", ""),
            "sample_id": ev.get("sample_id", sample_id),
            "Type": ev.get("Type", ev.get("type", "other")),
            "System_derived": ev.get("System_derived", ev.get("system_derived", "Unknown")),
            "Summary_of_evidence": ev.get("Summary_of_evidence", ev.get("summary_of_evidence", ev.get("summary_text", ""))),
            "Source": ev.get("Source", ev.get("source", ev.get("file_name", "")))
        }
        normalized_ev.append(norm_ev)
    
    # Log warning if no evidence
    if not normalized_ev:
        from config import log_event
        log_event(f"WARNING: No evidence provided for sample {sample_id}")

    # Build testing payload
    testing_payload = {
        "context": {
            "run_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "control_id": CONTROL_DETAILS[0]["id"],
            "control_name": selected_control,
            "sample_id": sample_id,
            "evidence_register_version": er_fname,
            "instruction": "IMPORTANT: Related test steps (e.g., TP-001, TP-002, TP-003, TP-004) often examine different aspects of the SAME evidence. If one step successfully uses evidence, related steps should also use that same evidence, extracting different fields/sections as needed. Only mark 'Unable to Test' if you have thoroughly examined ALL available evidence and confirmed the specific information is genuinely absent."
        },
        "Control_Details": CONTROL_DETAILS,
        "Test_Plan_Descriptions": TEST_PLAN_DESCRIPTIONS,
        "Evidence_Details": normalized_ev
    }

    try:
        client = get_openai_client()
        model_name = get_model_name()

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

        return {
            "control_description": parsed_obj.get("control_description", ""),
            "steps": parsed_obj.get("steps", []),
            "raw": wp_text
        }

    except Exception as e:
        return {
            "control_description": CONTROL_DETAILS[0]["description"] if CONTROL_DETAILS and CONTROL_DETAILS[0].get("description") else "",
            "steps": [],
            "raw": f"[Workpaper/testing prompt failed for Sample {sample_id}: {e}]"
        }

