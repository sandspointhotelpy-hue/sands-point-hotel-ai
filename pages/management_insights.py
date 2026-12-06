"""Management observations and deterministic anomaly checks."""

import streamlit as st

from backend.analytics.metrics import significant_changes
from backend.data.ingestion import REPORTS
from backend.exports.report_generator import briefing
from backend.utils.ui import sources_list


def management_insights(catalog, selected, start, end):
    st.title("Management Insights")
    if not selected:
        st.info("Select a business date with at least one report.")
        return
    blocks = briefing(selected, start, end)
    for title, facts in blocks[1:]:
        if title.startswith("Day-to-day"):
            continue
        with st.expander(title, expanded=True):
            for item in facts:
                if not item.startswith("Source: "):
                    st.text(item)
    sources_list(selected)

    st.subheader("Performance Changes")
    st.caption("Flags changes of at least 20% between consecutive calendar dates with verified figures "
               "and a positive prior-day value.")
    if len({source.day for source in selected}) < 2:
        st.info("At least two business dates are needed to test for daily changes.")
    else:
        findings = [
            f"{spec.label} changed {change:+.1%} between {before} and {after}."
            for key, spec in REPORTS.items() for before, after, change in significant_changes(selected, key)
        ]
        for finding in findings:
            st.warning(finding)
        if not findings:
            st.caption("No available consecutive-day comparisons crossed the threshold.")

    st.subheader("Items for Review")
    pending = [source for source in catalog.sources if source.day is None or start <= source.day <= end
               if source.report.issues or source.report.error or source.report.notes
               or source.selection != "Included"]
    if pending:
        for source in pending:
            st.text(f"{source.path.name} · {source.selection} · {len(source.report.issues):,} cell findings")
        st.caption("Open Data Quality Center for the affected workbook and Excel rows.")
    else:
        st.caption("No discovery or validation items were flagged in this scope.")
