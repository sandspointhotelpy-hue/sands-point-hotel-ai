"""Discover workbook layouts and read their saved cell values."""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
import re
from uuid import uuid4
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from backend.data.validation import validate_records
from backend.utils.helpers import clean_text, date_in_text, parse_date

@dataclass(frozen=True)
class ReportSpec:
    label: str
    filename_stem: str
    columns: tuple[str, ...]
    numbers: tuple[str, ...]
    dates: tuple[str, ...] = ()
    key: str | None = None
    aliases: tuple[tuple[str, str], ...] = ()


REPORTS = {
    "sales": ReportSpec(
        "Daily Sales", "Daily_Sales_Report",
        ("#", "POS Point", "Category Name", "Product Code", "Product Name",
         "Quantity", "Amount", "Shift Total", "Discount Total", "Tax Total"),
        ("#", "Quantity", "Amount", "Shift Total", "Discount Total", "Tax Total"),
        key="#",
    ),
    "rooms": ReportSpec(
        "Room Revenue", "Room_Revenue",
        ("#", "Res", "Guest Name", "Room Type", "Room", "Check In", "Check Out",
         "Res Status", "Amount"),
        ("#", "Amount"), ("Check In", "Check Out"), key="Res",
    ),
    "occupancy": ReportSpec(
        "Occupancy Statistics", "Occupancy_Statistics_Report",
        ("Room#", "Guest Name", "Mar.Seg", "Company", "Group", "Plan", "D.O.A",
         "D.O.D", "LS", "Nat.", "Pax", "Type", "Status", "Clf.", "Chg. BAR",
         "Charged", "Diff. Amt.", "E.Bed", "Nett", "S.O.B."),
        ("LS", "Pax", "Chg. BAR", "Charged", "Diff. Amt.", "E.Bed", "Nett"),
        ("D.O.A", "D.O.D"), aliases=(("S.O.B", "S.O.B."),),
    ),
}


@dataclass(frozen=True)
class Issue:
    check: str
    column: str
    row: int
    detail: str


@dataclass
class Report:
    filename: str = ""
    business_date: date | None = None
    date_source: str = ""
    worksheets: tuple[str, ...] = ()
    header_row: int = 0
    sheet: str = ""
    data: pd.DataFrame = field(default_factory=pd.DataFrame)
    raw: pd.DataFrame = field(default_factory=pd.DataFrame)
    issues: list[Issue] = field(default_factory=list)
    error: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if not self.filename:
            return "Missing"
        if self.error:
            return "Could not process"
        return "Loaded with findings" if self.issues else "Loaded"

    @property
    def report_date(self) -> date | None:
        return self.business_date or date_in_text(self.filename)


ERRORS = (OSError, ValueError, KeyError, TypeError, BadZipFile, ParseError,
          InvalidFileException, OverflowError, IndexError, RuntimeError, NotImplementedError)
DATE_LABEL = re.compile(r"^(business|report) date\s*[:=]?\s*(.*)$", flags=re.IGNORECASE)
HEADER_SCAN = 20


def open_excel(content):
    return load_workbook(BytesIO(content), read_only=True, data_only=True, keep_links=False)


def workbook_layout(content, keys=None):
    """Describe all matching sheets and explicitly labeled dates in report headers."""
    matches = []
    previews = {}
    dates = set()
    problems = []
    workbook = open_excel(content)
    try:
        sheets = tuple(workbook.sheetnames)
        for sheet in workbook.worksheets:
            for offset, row in enumerate(
                sheet.iter_rows(max_row=min(sheet.max_row or HEADER_SCAN, HEADER_SCAN),
                                values_only=True), start=1
            ):
                headers = [str(cell).strip() for cell in row]
                if offset == 1:
                    previews[sheet.title] = headers
                matched_row = False
                for key in (keys or REPORTS):
                    spec = REPORTS[key]
                    aliases = dict(spec.aliases)
                    normalized = [aliases.get(cell, cell) for cell in headers]
                    if all(normalized.count(column) == 1 for column in spec.columns):
                        positions = [normalized.index(column) for column in spec.columns]
                        extras = [headers[i] for i in range(len(headers))
                                  if i not in positions and row[i] is not None]
                        matches.append((key, sheet.title, offset, positions, extras))
                        matched_row = True
                if matched_row:
                    break
                for i, cell in enumerate(row):
                    match = DATE_LABEL.fullmatch(str(cell).strip())
                    if match:
                        value = match[2] or (row[i + 1] if i + 1 < len(row) else None)
                        day = parse_date(value) or date_in_text(str(value))
                        if day:
                            dates.add(day)
                        else:
                            problems.append(f"{sheet.title}, row {offset}: invalid labeled report date.")
        return sheets, previews, matches, dates, problems
    finally:
        workbook.close()


def inspect_report(content: bytes, filename: str, key: str | None = None):
    report = Report(filename=filename, business_date=date_in_text(filename), date_source="Filename")
    if report.business_date is None:
        report.date_source = "Unavailable"
    try:
        report.worksheets, previews, matches, dates, problems = workbook_layout(
            content, (key,) if key else None
        )
        report.notes.extend(problems)
        if len(dates) > 1:
            report.error = "Conflicting labeled business dates inside the workbook."
            return key, report
        if dates:
            explicit = next(iter(dates))
            if report.business_date and explicit != report.business_date:
                report.notes.append("The labeled business date conflicts with the filename date. "
                                    "The labeled workbook date takes precedence.")
            report.business_date, report.date_source = explicit, "Labeled workbook field"
        elif not report.business_date and problems:
            report.error = "A labeled business date is present and could not be read."
            return key, report
        if len(matches) != 1:
            if matches:
                report.error = "Unexpected layout. Multiple worksheets match a report schema."
            else:
                report.error = "Unexpected column structure. No worksheet matches the required report headers."
                if key:
                    spec = REPORTS[key]
                    aliases = dict(spec.aliases)
                    for sheet, columns in previews.items():
                        header = [aliases.get(column, column) for column in columns]
                        missing = [column for column in spec.columns if column not in header]
                        repeated = [column for column in spec.columns if header.count(column) > 1]
                        if missing:
                            report.notes.append(f"{sheet}: missing columns {', '.join(missing)}")
                        if repeated:
                            report.notes.append(f"{sheet}: repeated columns {', '.join(repeated)}")
            return key, report

        key, report.sheet, report.header_row, positions, extras = matches[0]
        if extras:
            report.notes.append("Columns outside the analytics schema: " + ", ".join(extras))
        if len(report.worksheets) > 1:
            report.notes.append("Analytics use the matching worksheet. All sheets are available in Report Explorer.")
        workbook = open_excel(content)
        try:
            rows = {}
            sheet = workbook[report.sheet]
            for row_number, row in enumerate(
                sheet.iter_rows(min_row=report.header_row + 1, values_only=True),
                start=report.header_row + 1
            ):
                values = [row[i] if i < len(row) else None for i in positions]
                if any(clean_text(value) is not None for value in values):
                    rows[row_number] = values
        finally:
            workbook.close()
        if not rows:
            report.error = "The matching worksheet has headers and no report records."
            return key, report

        spec = REPORTS[key]
        report.raw = pd.DataFrame.from_dict(rows, orient="index", columns=spec.columns, dtype=object)
        validate_records(report, spec, key)
    except ERRORS as exc:
        report.error = f"{type(exc).__name__}: {exc}"
    return key, report


def load_report(content: bytes, filename: str, key: str) -> Report:
    return inspect_report(content, filename, key)[1]


def read_worksheet(content, sheet_name, header_row=1):
    workbook = open_excel(content)
    try:
        rows = list(workbook[sheet_name].values)
    finally:
        workbook.close()
    if len(rows) < header_row:
        return pd.DataFrame()
    used = set()
    columns = []
    for i, value in enumerate(rows[header_row - 1], start=1):
        label = str(value).strip() if value is not None else f"Column {i}"
        label = label or f"Column {i}"
        name = label
        suffix = 2
        while name in used:
            name = f"{label} ({suffix})"
            suffix += 1
        used.add(name)
        columns.append(name)
    data = {i: list(row) for i, row in enumerate(rows[header_row:], header_row + 1)
            if any(clean_text(value) is not None for value in row)}
    return pd.DataFrame.from_dict(data, orient="index", columns=columns)


def save_version(raw_dir: Path, key: str, filename: str, content: bytes) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    version_dir = raw_dir / "versions" / key / f"{stamp}-{uuid4().hex[:8]}"
    stem = Path(filename.replace("\\", "/")).stem
    safe_stem = re.sub(r"[^A-Za-z0-9._ -]", "_", stem).strip(". ")[:120]
    # A fixed prefix also avoids reserved Windows filenames.
    target = version_dir / f"Upload_{safe_stem or REPORTS[key].filename_stem}.xlsx"
    version_dir.mkdir(parents=True, exist_ok=False)
    temporary = target.with_suffix(".part")
    try:
        temporary.write_bytes(content)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target
