"""Readable workbook-level and cell-level validation results."""

from dataclasses import asdict

import pandas as pd
import streamlit as st

from backend.data.discovery import coverage
from backend.data.ingestion import REPORTS
from backend.utils.ui import table


def data_quality(catalog, selected, start, end, raw_dir, *, hosted=False):
    st.title("Data Quality Center")
    if catalog.error:
        st.error(catalog.error)
    missing = coverage(selected, start, end)
    if missing:
        st.subheader("Missing Reports")
        table(pd.DataFrame(
            ({"Business date": str(day) if day else "Unavailable", "Report": REPORTS[key].label}
             for day, keys in missing.items() for key in keys)
        ))
    elif selected:
        st.success("All three report types are present on each observed business date in this range.")

    st.subheader("Workbook Processing")
    if not catalog.sources:
        st.info("There are no session workbooks." if hosted else "No Excel workbooks were discovered in data/raw.")
        return
    candidates = [source for source in catalog.sources if source.day is None or start is None
                  or start <= source.day <= end]
    if not candidates:
        st.info("No workbook files match the selected dates.")
        return
    table(pd.DataFrame([
        {"Workbook": str(source.path.relative_to(raw_dir)), "Business date": source.day,
         "Date evidence": source.report.date_source,
         "Report": REPORTS[source.key].label if source.key else "Unknown",
         "Processing": source.report.status, "Analytics": source.selection,
         "Records": len(source.report.raw), "Cell findings": len(source.report.issues)}
        for source in candidates
    ]))
    st.subheader("Validation Details")
    for source in candidates:
        report = source.report
        with st.expander(str(source.path.relative_to(raw_dir)),
                         expanded=bool(report.error or report.issues)):
            st.text(source.reference)
            if report.error:
                st.error(report.error)
            for note in report.notes:
                st.text(note)
            if not report.raw.empty:
                st.caption("Recognized columns · " + ", ".join(report.raw.columns))
            if report.issues:
                findings = pd.DataFrame(asdict(issue) for issue in report.issues).rename(columns={
                    "check": "Check", "column": "Column", "row": "Excel row", "detail": "Detail",
                })
                totals = findings["Check"].value_counts()
                st.caption(" · ".join(f"{name}: {count:,}" for name, count in totals.items()))
                table(findings)
            elif not report.error:
                st.caption("No cell-level findings.")
