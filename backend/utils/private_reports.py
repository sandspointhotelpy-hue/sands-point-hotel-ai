"""Streamlit controls for authorized access to persistent hotel reports."""

from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from backend.data.private_storage import PrivateStorageError, load_snapshot


def private_report_settings():
    try:
        return (
            st.secrets.get("SANDS_POINT_REPORT_TOKEN", ""),
            st.secrets.get("SANDS_POINT_ACCESS_CODE", ""),
        )
    except StreamlitSecretNotFoundError:
        return "", ""


def require_private_access(access_code):
    if not isinstance(access_code, str) or len(access_code) < 16:
        st.error("Private reports are locked until an access code is configured in Streamlit Secrets.")
        st.stop()

    expected = sha256(access_code.encode()).hexdigest()
    if st.session_state.get("private_access") == expected:
        return

    st.title("Sands Point Hotel")
    with st.form("private_report_access", clear_on_submit=True):
        code = st.text_input("Hotel access code", type="password")
        submitted = st.form_submit_button("Unlock reports", type="primary")
    if submitted:
        if compare_digest(sha256(code.encode()).hexdigest(), expected):
            st.session_state["private_access"] = expected
            st.rerun()
        st.error("That access code was incorrect.")
    st.stop()


def refresh_private_reports(raw_dir, token):
    """Keep the last complete snapshot when a refresh fails."""
    if not token:
        return
    refresh = st.sidebar.button("Refresh private reports", width="stretch")
    if st.session_state.get("private_reports_attempted") and not refresh:
        if error := st.session_state.get("private_reports_error"):
            st.sidebar.warning(error)
        return

    st.session_state["private_reports_attempted"] = True
    snapshot = TemporaryDirectory(prefix="private-reports-", dir=raw_dir)
    try:
        with st.spinner("Loading private hotel reports"):
            count = load_snapshot(Path(snapshot.name), token)
    except (PrivateStorageError, OSError) as exc:
        snapshot.cleanup()
        message = str(exc) if isinstance(exc, PrivateStorageError) else "Could not stage the private reports."
        st.session_state["private_reports_error"] = message
        st.sidebar.warning(message)
    else:
        previous = st.session_state.pop("private_reports_snapshot", None)
        if previous is not None:
            previous.cleanup()
        st.session_state["private_reports_snapshot"] = snapshot
        st.session_state.pop("private_reports_error", None)
        st.session_state.pop("business_date_range", None)
        st.sidebar.caption(f"{count} shared workbooks loaded from private storage.")
