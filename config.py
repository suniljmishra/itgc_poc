"""
Configuration constants and data structures for ITGC Testing Automation.
"""
import logging
import os

# --- Logging ---
log_file = "app_log.log"
logging.basicConfig(
    filename=log_file,
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

def log_event(message: str):
    """Log an event message."""
    logging.info(message)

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

