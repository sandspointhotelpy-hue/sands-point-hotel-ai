"""Plotly figures built from verified report aggregates."""

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from backend.analytics.metrics import amount_by, room_type_amounts, status_counts, trend
from backend.analytics.query_engine import metric_table

COLORS = {"sales": "#147D76", "rooms": "#285A82", "occupancy": "#8D6331"}


def bar(frame, category, measure, key):
    display = frame.dropna(subset=[measure])
    fmt = ",.0f" if ("IDs" in measure or measure == "Records") else ",.2f"
    figure = go.Figure(go.Bar(
        x=display[measure].astype(float), y=display[category].astype(str),
        orientation="h", marker_color=COLORS[key],
        hovertemplate=f"%{{y}}<br>{measure}: %{{x:{fmt}}}<extra></extra>",
    ))
    figure.update_yaxes(autorange="reversed", title=None, automargin=True)
    figure.update_xaxes(title=measure, tickformat=fmt)
    figure.update_layout(template="plotly_white", height=max(235, 36 * len(display) + 85),
                         margin=dict(t=10, b=40, l=8, r=15))
    return figure


def history(series):
    figure = make_subplots(rows=len(series), cols=1, shared_xaxes=True,
                           subplot_titles=[label for _, label, _ in series],
                           vertical_spacing=0.12)
    for row, (key, label, frame) in enumerate(series, start=1):
        values = [float(value) if pd.notna(value) else None for value in frame["Value"]]
        fmt = ",.0f" if key == "occupancy" else ",.2f"
        figure.add_trace(go.Scatter(
            x=frame["Business date"], y=values, name=label,
            mode="lines+markers", line={"color": COLORS[key]},
            customdata=frame["Workbook"].tolist(), connectgaps=False,
            hovertemplate=f"%{{x|%Y-%m-%d}}<br>%{{y:{fmt}}}<br>%{{customdata}}<extra></extra>",
        ), row=row, col=1)
        figure.update_yaxes(tickformat=fmt, row=row, col=1)
    figure.update_xaxes(tickformat="%b %d", title_text="Business date", row=len(series), col=1)
    figure.update_layout(template="plotly_white", showlegend=False, height=210 * len(series),
                         margin=dict(t=35, b=45, l=70, r=20))
    return figure

@dataclass(frozen=True)
class DashboardChart:
    title: str
    figure: go.Figure | None
    caption: str = ""


def dashboard_charts(selected, sales, room_source, occupancy):
    def breakdown(title, values, category, measure, key, caption=""):
        if values.empty or values.isna().all():
            return DashboardChart(title, None)
        frame = metric_table(values, category, measure)
        return DashboardChart(title, bar(frame, category, measure, key), caption)

    rooms_date = f"Room Revenue report · {room_source.day}" if room_source else ""
    occupancy_date = f"Occupancy Statistics report · {occupancy.day}" if occupancy else ""
    reservations = (status_counts(room_source.report, "Res Status", "Res")
                    if room_source else pd.Series(dtype="int64"))
    occupancy_status = (status_counts(occupancy.report, "Status")
                        if occupancy else pd.Series(dtype="int64"))
    days = sorted({source.day for source in selected})
    series = []
    if len(days) >= 2:
        for key, label in (("sales", "POS Shift Total"), ("rooms", "Reported Room Amount"),
                           ("occupancy", "Rooms Marked In House")):
            data = trend(selected, key)
            if not data.empty and data["Value"].notna().any():
                aligned = data.set_index("Business date").reindex(days).rename_axis("Business date").reset_index()
                series.append((key, label, aligned))
    trend_caption = (
        "Add a second observed business date to view historical trends." if len(days) < 2 else
        "Each point represents a single workbook date. Gaps indicate unavailable values." if series else
        "The selected reports have no verified trend values."
    )

    return (
        breakdown("Sales by Category", amount_by(sales, "Category Name", "Shift Total"),
                  "Category Name", "Shift Total", "sales"),
        breakdown("Sales by POS Point", amount_by(sales, "POS Point", "Shift Total"),
                  "POS Point", "Shift Total", "sales"),
        breakdown("Room Revenue by Room Type", room_type_amounts(room_source),
                  "Room Type", "Reported Amount", "rooms", rooms_date),
        breakdown("Reservation Status", reservations, "Status", "Distinct IDs", "rooms", rooms_date),
        breakdown("Occupancy Status", occupancy_status, "Status", "Records", "occupancy", occupancy_date),
        DashboardChart("Historical Trends", history(series) if series else None, trend_caption),
    )
