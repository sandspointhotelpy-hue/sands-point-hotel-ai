"""Plotly figures built from verified report aggregates."""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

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
