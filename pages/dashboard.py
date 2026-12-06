"""Executive dashboard for the selected business dates."""

import pandas as pd
import streamlit as st

from backend.analytics.metrics import (
    amount_by, distinct_reservations, in_house_count, latest, report_amount,
    room_type_amounts, sales_rows, status_counts, trend,
)
from backend.analytics.query_engine import metric_table
from backend.analytics.visualizations import history
from backend.data.discovery import coverage
from backend.data.ingestion import REPORTS
from backend.utils.helpers import money
from backend.utils.ui import show_bar, sources_list


def dashboard(catalog, selected, start, end, *, hosted=False):
    st.title("Management Dashboard")
    if not selected:
        guidance = ("Shared reports load automatically after the app owner connects private GitHub storage."
                    if hosted else
                    "Add workbooks in Report Explorer or copy them into data/raw, then refresh the folder.")
        st.info("No dated reports are available for this selection. " + guidance)
        return
    missing = coverage(selected, start, end)
    if missing:
        st.warning("Report gaps · " + " | ".join(
            f"{day}: {', '.join(REPORTS[key].label for key in keys)}" for day, keys in missing.items()
        ))

    sales = sales_rows(selected)
    room_source = latest(selected, "rooms")
    occupancy = latest(selected, "occupancy")
    room_amount = report_amount(room_source)
    reservations = distinct_reservations(room_source)
    in_house = in_house_count(occupancy.report) if occupancy else None
    metrics = (
        ("POS Sales · Shift Total", money(sales["Shift Total"].sum()) if not sales.empty else None,
         f"{sum(source.key == 'sales' for source in selected)} POS workbook date(s) in range."),
        ("Room Revenue · Reported Amount", money(room_amount) if room_amount is not None else None,
         f"Latest room report · {room_source.day}" if room_source else ""),
        ("Reservations in Report", reservations, f"{room_source.day} · Distinct Res IDs" if room_source else ""),
        ("Rooms Marked In House", in_house, f"{occupancy.day} · Distinct room numbers" if occupancy else ""),
    )
    for column, (label, value, help_text) in zip(st.columns(4), metrics):
        column.metric(label, value if value is not None else "Unavailable", border=True)
        if help_text:
            column.caption(help_text)
    st.caption("POS uses reconciled Shift Total. Room Amount retains its workbook scope. "
               "An occupancy rate requires a confirmed room inventory.")
    sources_list(selected)

    for column, field, title in zip(st.columns(2), ("Category Name", "POS Point"),
                                    ("Sales by Category", "Sales by POS Point")):
        with column:
            show_bar(title, metric_table(amount_by(sales, field, "Shift Total"), field, "Shift Total"),
                     field, "Shift Total", "sales")
    room_types, statuses = st.columns(2)
    with room_types:
        show_bar("Room Revenue by Room Type", metric_table(room_type_amounts(room_source),
                                                           "Room Type", "Reported Amount"),
                 "Room Type", "Reported Amount", "rooms")
    with statuses:
        values = (status_counts(room_source.report, "Res Status", "Res") if room_source
                  else pd.Series(dtype="int64"))
        show_bar("Reservation Status", metric_table(values, "Status", "Distinct IDs"),
                 "Status", "Distinct IDs", "rooms")
    values = status_counts(occupancy.report, "Status") if occupancy else pd.Series(dtype="int64")
    show_bar("Occupancy Status", metric_table(values, "Status", "Records"),
             "Status", "Records", "occupancy")

    st.subheader("Historical Trends")
    if len({source.day for source in selected}) < 2:
        st.caption("Add a second observed business date to view historical trends.")
        return
    days = sorted({source.day for source in selected})
    series = []
    for key, label in (("sales", "POS Shift Total"), ("rooms", "Reported Room Amount"),
                       ("occupancy", "Rooms Marked In House")):
        data = trend(selected, key)
        if not data.empty and data["Value"].notna().any():
            aligned = data.set_index("Business date").reindex(days).rename_axis("Business date").reset_index()
            series.append((key, label, aligned))
    if series:
        st.plotly_chart(history(series), width="stretch")
        st.caption("Each point represents a single workbook date. Gaps on observed dates indicate unavailable values.")
    else:
        st.caption("The selected reports have no verified trend values.")
