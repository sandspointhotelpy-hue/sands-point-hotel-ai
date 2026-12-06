"""Choose and download briefings and dashboard visuals."""

import streamlit as st

from backend.analytics.metrics import latest, sales_rows
from backend.analytics.visualizations import dashboard_charts
from backend.exports.report_generator import briefing, briefing_pdf, briefing_text, export_zip, visuals_html


def reports_exports(selected, start, end):
    st.title("Reports and Exports")
    if not selected:
        st.info("Choose a date range with available reports to prepare a download.")
        return

    period = str(start) if start == end else f"{start} to {end}"
    st.caption(f"Business dates · {period}")
    st.write("Select the briefings and visuals you want to download.")
    briefings, visuals = st.columns([1, 1.5], gap="large")

    with briefings:
        st.subheader("Executive briefing")
        pdf = st.checkbox("PDF briefing", key="export_briefing_pdf")
        text = st.checkbox("Plain-text briefing", key="export_briefing_text")

    with visuals:
        st.subheader("Dashboard visuals")
        charts = dashboard_charts(selected, sales_rows(selected), latest(selected, "rooms"),
                                  latest(selected, "occupancy"))
        chosen = []
        for chart in charts:
            available = chart.figure is not None
            if st.checkbox(chart.title, key=f"export_chart_{chart.title}", disabled=not available,
                           help=chart.caption or (None if available else "No verified values in this date range.")):
                if available:
                    chosen.append(chart)
        st.caption("Selected charts open together in one interactive HTML file.")

    stamp = str(start) if start == end else f"{start}-to-{end}"
    files = []
    if pdf or text:
        blocks = briefing(selected, start, end)
        if pdf:
            files.append((f"sands-point-briefing-{stamp}.pdf", briefing_pdf(blocks), "application/pdf"))
        if text:
            files.append((f"sands-point-briefing-{stamp}.txt", briefing_text(blocks), "text/plain"))
    if chosen:
        files.append((f"sands-point-visuals-{stamp}.html", visuals_html(chosen, start, end), "text/html"))

    if len(files) > 1:
        data = export_zip((filename, content) for filename, content, _ in files)
        st.download_button("Download selected items (.zip)", data, f"sands-point-exports-{stamp}.zip",
                           "application/zip", type="primary", on_click="ignore")
    elif files:
        filename, data, mime = files[0]
        label = {"application/pdf": "Download briefing (.pdf)",
                 "text/plain": "Download briefing (.txt)",
                 "text/html": "Download visuals (.html)"}[mime]
        st.download_button(label, data, filename, mime, type="primary", on_click="ignore")
    else:
        st.download_button("Download selected items", b"", disabled=True, type="primary")
