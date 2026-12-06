"""Validation rules shared by discovery, analytics, and uploads."""

import pandas as pd

from backend.utils.helpers import clean_text, parse_date, parse_number


def validate_records(report, spec, key):
    from backend.data.ingestion import Issue

    report.data = report.raw.copy()
    for row_number, row in report.raw.iterrows():
        for column, value in row.items():
            value = clean_text(value)
            if value is None:
                report.issues.append(Issue(
                    "Missing value", column, row_number, "Blank cell or formula without a saved value."
                ))
            elif column in spec.numbers:
                value = parse_number(value)
                if value is None or (column in ("#", "LS", "Pax") and
                                     (value != value.to_integral_value() or value < 0)):
                    report.issues.append(Issue(
                        "Invalid numerical value", column, row_number,
                        "Expected a finite number" + (
                            " and a nonnegative whole number." if column in ("#", "LS", "Pax") else "."
                        )
                    ))
                    value = None
            elif column in spec.dates:
                value = parse_date(value)
                if value is None:
                    report.issues.append(Issue(
                        "Invalid date", column, row_number, "Expected an Excel date or YYYY-MM-DD."
                    ))
            else:
                value = str(value)
            report.data.at[row_number, column] = value

    if spec.dates:
        start, end = spec.dates
        for row_number, first, last in report.data[[start, end]].itertuples(name=None):
            if first is not None and last is not None and last < first:
                report.issues.append(Issue("Invalid date", end, row_number, f"Earlier than {start}."))

    record_columns = [column for column in spec.columns if column != "#"]
    comparable = report.raw[record_columns].map(clean_text)
    # The sales export's ordinal distinguishes separate lines with equal values.
    if key == "sales":
        comparable.insert(0, "#", report.data["#"])
    for row_number in comparable.index[comparable.duplicated(keep=False)]:
        report.issues.append(Issue("Duplicate record", "All fields", row_number,
                                   "This row matches another report record."))
    if spec.key:
        identifiers = report.data[spec.key].dropna()
        for row_number in identifiers.index[identifiers.duplicated(keep=False)]:
            report.issues.append(Issue("Repeated identifier", spec.key, row_number,
                                       "Review the repeated identifier before using financial totals."))
    if key == "sales":
        fields = ["Amount", "Shift Total", "Discount Total", "Tax Total"]
        for row, amount, shift, discount, tax in report.data[fields].itertuples(name=None):
            if None not in (amount, shift, discount, tax) and amount - discount + tax != shift:
                report.issues.append(Issue("Reconciliation mismatch", "Shift Total", row,
                                           "Expected Amount minus Discount Total plus Tax Total."))
    if key == "occupancy":
        pairs = report.data[["Room#", "Status"]].dropna().copy()
        pairs["Status"] = pairs["Status"].str.casefold()
        counts = pairs.groupby("Room#")["Status"].transform("nunique")
        for row_number in pairs.index[counts.gt(1)]:
            report.issues.append(Issue("Conflicting room status", "Status", row_number,
                                       "This room appears with multiple statuses in the workbook."))
    return report
