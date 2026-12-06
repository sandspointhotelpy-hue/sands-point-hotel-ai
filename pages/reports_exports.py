"""Export the current report briefing, explorer selection, or query result."""

import streamlit as st

from backend.exports.report_generator import briefing, briefing_pdf, briefing_text, query_csv, spreadsheet

EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def reports_exports(selected, start, end):
    st.title("Reports and Exports")
    st.subheader("Management Summary")
    if selected:
        blocks = briefing(selected, start, end)
        st.caption(f"Selected business dates · {start} to {end}")
        pdf, text = st.columns(2)
        pdf.download_button("Download management summary PDF", briefing_pdf(blocks),
                            file_name=f"sands-point-briefing-{end}.pdf", mime="application/pdf")
        text.download_button("Download executive briefing", briefing_text(blocks),
                             file_name=f"sands-point-briefing-{end}.txt", mime="text/plain")
    else:
        st.caption("Choose a date range with reports to generate a briefing.")
    st.subheader("Filtered Workbook")
    selection = st.session_state.get("explorer_export")
    if selection is None:
        st.caption("Open Report Explorer and filter a worksheet to prepare this export.")
    else:
        frame, source = selection
        st.text(source.reference)
        st.caption(f"{len(frame):,} records")
        st.download_button("Download filtered Excel", spreadsheet(frame, [source]),
                           file_name="sands-point-filtered.xlsx", mime=EXCEL_MIME)
    st.subheader("Latest Assistant Result")
    chat = st.session_state.get("hotel_chat", [])
    if not chat or not chat[-1][1].sources:
        st.caption("Ask the AI Management Assistant a report question to prepare a CSV.")
    else:
        answer = chat[-1][1]
        st.text(answer.title)
        st.download_button("Download latest query CSV", query_csv(answer),
                           file_name="sands-point-query.csv", mime="text/csv")
