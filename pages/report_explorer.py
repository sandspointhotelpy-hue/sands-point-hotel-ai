"""Browse local workbooks, inspect worksheets, and save new report versions."""

import pandas as pd
import streamlit as st

from backend.data.discovery import filename_hint
from backend.data.ingestion import ERRORS, REPORTS, inspect_report, read_worksheet, save_version
from backend.exports.report_generator import spreadsheet
from backend.utils.ui import table

EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@st.cache_data(show_spinner=False, max_entries=30)
def preview(content, worksheet, header_row):
    return read_worksheet(content, worksheet, header_row)


def filter_rows(frame, search="", column=None, contains="", sort=None, descending=False):
    result = frame
    if search:
        matches = frame.apply(lambda values: values.astype(str).str.contains(search, case=False, regex=False))
        result = result.loc[matches.any(axis=1)]
    if column and contains:
        result = result.loc[result[column].astype(str).str.contains(contains, case=False, regex=False)]
    if sort:
        values = result[sort].dropna()
        if not values.empty and values.map(type).nunique() > 1 and not pd.api.types.is_numeric_dtype(values):
            result = result.sort_values(sort, ascending=not descending, kind="stable",
                                        key=lambda values: values.astype("string"))
        else:
            result = result.sort_values(sort, ascending=not descending, kind="stable")
    return result


def identify_upload(content, filename):
    return inspect_report(content, filename, filename_hint(filename))


def add_workbooks(raw_dir):
    generation = st.session_state.get("workbook_upload_generation", 0)
    uploads = st.file_uploader("Excel workbooks", type="xlsx", accept_multiple_files=True,
                               key=f"workbook_upload_{generation}")
    valid = []
    for upload in uploads:
        content = upload.getvalue()
        key, report = identify_upload(content, upload.name)
        if not key or report.error:
            st.error(f"{upload.name} · {report.error or 'Unsupported report'}")
            for note in report.notes:
                st.text(note)
            continue
        if report.business_date is None:
            st.warning(f"{upload.name} needs a YYYY-MM-DD filename date or a Business Date field for analytics.")
        st.caption(f"{upload.name} · {REPORTS[key].label} · {len(report.raw):,} records · "
                   f"{len(report.issues):,} findings")
        valid.append((key, upload.name, content))

    if valid and st.button(f"Save {len(valid)} workbook" + ("s" if len(valid) != 1 else ""), type="primary"):
        saved, errors = [], []
        for key, name, content in valid:
            try:
                save_version(raw_dir, key, name, content)
            except OSError:
                errors.append(name)
            else:
                saved.append(name)
        if saved:
            st.session_state["saved_workbooks"] = saved
            st.session_state["workbook_upload_errors"] = errors
            st.session_state["workbook_upload_generation"] = generation + 1
            st.session_state.pop("business_date_range", None)
            st.rerun()
        if errors:
            st.error("Could not save " + ", ".join(errors) + ".")


def report_explorer(catalog, raw_dir, *, hosted=False):
    st.title("Report Explorer")
    if saved := st.session_state.pop("saved_workbooks", None):
        st.success("Saved " + ", ".join(saved) + ".")
    if errors := st.session_state.pop("workbook_upload_errors", None):
        st.error("Could not save " + ", ".join(errors) + ".")
    if hosted:
        st.caption("Shared workbooks load automatically from private GitHub storage.")
    else:
        with st.expander("Add workbooks"):
            add_workbooks(raw_dir)
    available = [source for source in catalog.sources if source.report.worksheets]
    if not available:
        message = ("No shared reports have loaded. The app owner manages the private GitHub connection."
                   if hosted else "No readable workbooks were discovered in data/raw.")
        st.info(message)
        return
    pos = st.selectbox("Workbook", range(len(available)), format_func=lambda i: (
        f"{available[i].path.relative_to(raw_dir)} · {available[i].day or 'Undated'} "
        f"· {available[i].selection}"
    ))
    source = available[pos]
    worksheet = st.selectbox("Worksheet", source.report.worksheets)
    st.text(f"{source.day or 'Business date unavailable'} · {source.report.date_source} · {source.selection}")
    try:
        reader = read_worksheet if hosted else preview
        frame = reader(source.path.read_bytes(), worksheet,
                        source.report.header_row if worksheet == source.report.sheet and source.report.header_row else 1)
    except ERRORS as exc:
        st.error(f"Could not preview this worksheet. {exc}")
        return
    if frame.empty:
        st.info("This sheet has no records below its header.")
        return
    names = frame.columns.tolist()
    search = st.text_input("Search all fields")
    left, middle, right = st.columns(3)
    column = left.selectbox("Filter column", [None, *names], format_func=lambda name: name or "Any")
    contains = middle.text_input("Contains text", disabled=column is None)
    sort = right.selectbox("Sort by", [None, *names], format_func=lambda name: name or "Worksheet order")
    descending = right.checkbox("Descending", disabled=sort is None)
    filtered = filter_rows(frame, search.strip(), column, contains.strip(), sort, descending)
    export = filtered.copy()
    index_name = "Excel row" if "Excel row" not in export else "Source Excel row"
    export.insert(0, index_name, export.index)
    st.caption(f"{len(export):,} of {len(frame):,} worksheet records")
    if export.empty:
        st.info("No records match the current search and filters.")
    else:
        table(export)
    st.session_state["explorer_export"] = (export, source)
    st.download_button("Download filtered Excel", spreadsheet(export, [source]),
                       file_name="sands-point-filtered.xlsx", mime=EXCEL_MIME)
