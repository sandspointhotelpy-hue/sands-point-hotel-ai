"""Executive dashboard for the selected business dates."""

import streamlit as st

from backend.analytics.metrics import (
    distinct_reservations, in_house_count, latest, report_amount, sales_rows,
)
from backend.analytics.visualizations import dashboard_charts
from backend.data.discovery import coverage
from backend.data.ingestion import REPORTS
from backend.utils.helpers import money
from backend.utils.ui import sources_list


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


    charts = dashboard_charts(selected, sales, room_source, occupancy)
    for pair in (charts[:2], charts[2:4]):
        for column, chart in zip(st.columns(2), pair):
            with column:
                show_chart(chart)
    for chart in charts[4:]:
        show_chart(chart)


def show_chart(chart):
    st.subheader(chart.title)
    if chart.figure is None:
        st.caption(chart.caption or "Verified data is unavailable for this chart.")
    else:
        st.plotly_chart(chart.figure, width="stretch", key=f"dashboard_chart_{chart.title}")
        if chart.caption:
            st.caption(chart.caption)
