"""Shared Streamlit rendering for source context and report data."""

from decimal import Decimal

import pandas as pd
import streamlit as st

from backend.analytics.visualizations import bar


def sources_list(sources, *, expanded=False):
    if sources:
        with st.expander("Source workbooks", expanded=expanded):
            for source in sources:
                st.text(source.reference)


def table(frame):
    if not frame.empty:
        formatted = frame.map(lambda value: float(value) if isinstance(value, Decimal) else value)
        for column in formatted:
            values = formatted[column].dropna()
            if not values.empty and values.map(type).nunique() > 1:
                if not pd.api.types.is_numeric_dtype(formatted[column]):
                    formatted[column] = formatted[column].map(
                        lambda value: str(value) if pd.notna(value) else None
                    )
        st.dataframe(formatted, width="stretch", hide_index=True)


def show_bar(title, frame, category, measure, key, *, widget_key=None):
    if title:
        st.subheader(title)
    if frame.empty or frame[measure].isna().all():
        st.caption("Verified data is unavailable for this chart.")
    else:
        st.plotly_chart(bar(frame, category, measure, key), width="stretch", key=widget_key)
