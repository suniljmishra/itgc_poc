"""
Evidence register generation service.
"""
from datetime import datetime
from typing import Dict, List, Any, Tuple, Optional

from config import CONTROL_DETAILS, EVIDENCE_PROMPT_PATH
from services.ai_client import get_openai_client, get_model_name
from utils.json_parsing import parse_json_best_effort, synthesize_minimal_er
from utils.helpers import base_name, load_text_file
import json


def generate_evidence_register(
    selected_control: str,
    sample_size: int,
    mapping_rows: List[Dict],
    all_file_summaries: List[Dict],
    mapping_columns: List[str],
    uploaded_control_file_name: str
) -> Tuple[Optional[List[Dict]], Optional[str], bool]:
    """
    Generate an evidence register using AI.
    
    Returns:
        Tuple of (evidence_register, raw_response, fallback_used)
    """
    # Load prompt
    evidence_system_prompt = load_text_file(EVIDENCE_PROMPT_PATH)
    if evidence_system_prompt.startswith("[ERROR"):
        raise RuntimeError(f"Could not load Prompt 1: {EVIDENCE_PROMPT_PATH}")

    # Build payload
    er_payload = {
        "context": {
            "run_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "control_id": CONTROL_DETAILS[0]["id"],
            "control_name": selected_control,
            "sample_size": int(sample_size),
            "mapping_meta": {
                "file_name": base_name(uploaded_control_file_name),
                "row_count": len(mapping_rows),
                "columns": mapping_columns
            }
        },
        "mapping_sheet": mapping_rows,
        "files": all_file_summaries
    }

    # Initialize OpenAI client
    try:
        client = get_openai_client()
        model_name = get_model_name()
    except ValueError as e:
        raise RuntimeError(str(e))

    # Generate evidence register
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

    return ER, er_raw, er_fallback_used

