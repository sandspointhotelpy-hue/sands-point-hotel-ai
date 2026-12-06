"""Entry point for the local Sands Point Hotel Management Intelligence platform."""

from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from backend.data.discovery import discover
from backend.data.ingestion import inspect_report
from backend.utils.private_reports import (
    private_report_settings, refresh_private_reports, require_private_access,
)
from pages.ai_assistant import ai_assistant
from pages.dashboard import dashboard
from pages.data_quality import data_quality
from pages.management_insights import management_insights
from pages.report_explorer import report_explorer
from pages.reports_exports import reports_exports

PROJECT = Path(__file__).resolve().parent
RAW_DIR = PROJECT / "data" / "raw"


@st.cache_data(show_spinner=False, max_entries=80)
def cached_workbook(content, filename, hint):
    return inspect_report(content, filename, hint)


def main(*, hosted=False):
    st.set_page_config(page_title="Sands Point Hotel | Management Intelligence", layout="wide")
    st.sidebar.title("Sands Point Hotel")
    if hosted:
        report_token, access_code = private_report_settings()
        if report_token or access_code:
            require_private_access(access_code)
        if st.sidebar.button("Clear session workbooks", width="stretch"):
            for key in ("private_reports_snapshot", "private_reports_attempted", "private_reports_error",
                        "hosted_workspace", "business_date_range", "hotel_chat", "hotel_plan",
                        "explorer_export", "saved_workbooks", "workbook_upload_errors"):
                st.session_state.pop(key, None)
            st.session_state["workbook_upload_generation"] = st.session_state.get(
                "workbook_upload_generation", 0) + 1
        if "hosted_workspace" not in st.session_state:
            st.session_state["hosted_workspace"] = TemporaryDirectory(prefix="sands-point-session-")
        raw_dir = Path(st.session_state["hosted_workspace"].name)
        refresh_private_reports(raw_dir, report_token)
        st.sidebar.caption("Additional uploads are available in this browser session.")
    else:
        raw_dir = RAW_DIR
        if st.sidebar.button("Refresh report folder", width="stretch"):
            cached_workbook.clear()
            st.session_state.pop("business_date_range", None)
    with st.spinner("Checking report workbooks"):
        catalog = discover(raw_dir) if hosted else discover(raw_dir, cached_workbook)
    start = end = None
    selected = []
    st.sidebar.subheader("Business dates")
    if catalog.dates:
        earliest, latest = catalog.dates[0], catalog.dates[-1]
        current = st.session_state.get("business_date_range", ())
        if any(day < earliest or day > latest for day in current):
            st.session_state.pop("business_date_range", None)
        period = st.sidebar.date_input("Date range", value=(earliest, latest), min_value=earliest,
                                       max_value=latest, key="business_date_range")
        if period:
            start, end = period[0], period[-1]
            selected = catalog.select(start, end)
        if len(period) < 2 and earliest != latest:
            st.sidebar.caption("Choose an end date to expand the range.")
    else:
        st.sidebar.caption("No business dates are available.")
    location = "available" if hosted else "in data/raw"
    st.sidebar.caption(f"{len(catalog.sources):,} workbooks {location}")
    default_day = max((source.day for source in selected), default=end)
    pages = [
        st.Page(lambda: dashboard(catalog, selected, start, end, hosted=hosted),
                title="Dashboard", url_path="dashboard", default=True),
        st.Page(lambda: ai_assistant(catalog, default_day, PROJECT, hosted=hosted),
                title="AI Management Assistant", url_path="assistant"),
        st.Page(lambda: report_explorer(catalog, raw_dir, hosted=hosted), title="Report Explorer", url_path="explorer"),
        st.Page(lambda: data_quality(catalog, selected, start, end, raw_dir, hosted=hosted),
                title="Data Quality Center", url_path="quality"),
        st.Page(lambda: management_insights(catalog, selected, start, end),
                title="Management Insights", url_path="insights"),
        st.Page(lambda: reports_exports(selected, start, end),
                title="Reports and Exports", url_path="exports"),
    ]
    st.navigation(pages).run()


if __name__ == "__main__":
    main()
