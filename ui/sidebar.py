"""
Sidebar UI components for the ITGC Testing Automation app.
"""
import streamlit as st

from config import CONTROL_DETAILS, log_event


def render_sidebar():
    """Render the sidebar with all controls and file uploads."""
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
        "Mapping Sheet",
        type=["xlsx", "xls"],
        key="control_mapping",
        label_visibility="hidden"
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
        "Evidence Files",
        type=["xlsx", "png", "pdf", "docx", "csv", "txt", "log", "json", "jpg", "jpeg", "tif", "tiff"],
        accept_multiple_files=True,
        key="evidence",
        label_visibility="hidden"
    )
    if uploaded_evidence_files:
        st.sidebar.success(f"{len(uploaded_evidence_files)} evidence file(s) uploaded.")
        for f in uploaded_evidence_files:
            log_event(f"Evidence file uploaded: {f.name}")

    return selected_control, sample_size, uploaded_control_file, uploaded_evidence_files

