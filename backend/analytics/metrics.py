"""Report-scoped calculations for dashboards, queries, and exports."""

from decimal import Decimal

import pandas as pd

from backend.data.ingestion import Report
from backend.utils.helpers import clean_text


def financial_rows(report: Report, key: str) -> pd.DataFrame:
    """Return reconciled rows only when a complete report total is meaningful."""
    if key == "sales":
        fields = ["#", "Amount", "Shift Total", "Discount Total", "Tax Total"]
    else:
        fields = ["Res", "Amount"]
    if report.data.empty or report.data[fields].isna().any().any() or any(
        issue.check in {"Duplicate record", "Repeated identifier", "Reconciliation mismatch"}
        for issue in report.issues
    ):
        return pd.DataFrame()
    return report.data


def amount_by(rows: pd.DataFrame, group: str, amount: str) -> pd.Series:
    if rows.empty:
        return pd.Series(dtype=object)
    return rows.groupby(rows[group].fillna("(Missing)"))[amount].sum().sort_values(ascending=False)


def status_counts(report: Report, column: str, identifier: str | None = None) -> pd.Series:
    if report.data.empty:
        return pd.Series(dtype="int64")
    fields = [field for field in report.raw.columns if field != "#"]
    repeated = report.raw[fields].map(clean_text).duplicated()
    rows = report.data.loc[~repeated].copy()
    rows[column] = rows[column].fillna("(Missing)")
    if identifier:
        return rows.dropna(subset=[identifier]).groupby(column)[identifier].nunique().sort_values(
            ascending=False
        )
    return rows[column].value_counts()


def in_house_count(report: Report) -> int | None:
    if report.data.empty or report.data[["Room#", "Status"]].isna().any().any() or any(
        issue.check == "Conflicting room status" for issue in report.issues
    ):
        return None
    in_house = report.data["Status"].str.casefold().eq("in house")
    return report.data.loc[in_house, "Room#"].nunique()


def latest(selected, key):
    return max((source for source in selected if source.key == key),
               key=lambda source: source.day, default=None)


def report_amount(source):
    if source is None or source.key not in ("sales", "rooms"):
        return None
    rows = financial_rows(source.report, source.key)
    if rows.empty:
        return None
    column = "Shift Total" if source.key == "sales" else "Amount"
    return rows[column].sum()


def sales_rows(selected):
    sources = [source for source in selected if source.key == "sales"]
    frames = [financial_rows(source.report, "sales") for source in sources]
    if not frames or any(rows.empty for rows in frames):
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def room_type_amounts(source):
    if source is None:
        return pd.Series(dtype=object)
    return amount_by(financial_rows(source.report, "rooms"), "Room Type", "Amount")


def distinct_reservations(source):
    if source is None or source.report.data["Res"].isna().any():
        return None
    return source.report.data["Res"].nunique()


def trend(selected, key):
    rows = []
    for source in selected:
        if source.key == key:
            value = (in_house_count(source.report) if key == "occupancy" else report_amount(source))
            rows.append({"Business date": source.day, "Value": value, "Workbook": source.path.name})
    return pd.DataFrame(rows, columns=["Business date", "Value", "Workbook"])


def significant_changes(selected, key, threshold=Decimal("0.20")):
    series = trend(selected, key)
    previous = None
    findings = []
    for day, value, _ in series.itertuples(index=False, name=None):
        if pd.isna(value):
            previous = None
            continue
        if previous is not None:
            before_day, before = previous
            if (day - before_day).days == 1 and before > 0:
                change = (Decimal(str(value)) - Decimal(str(before))) / Decimal(str(before))
                if abs(change) >= threshold:
                    findings.append((before_day, day, change))
        previous = day, value
    return findings
