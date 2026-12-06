"""Create in-memory CSV, Excel, text, and PDF exports."""

from collections import defaultdict
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from backend.analytics.metrics import significant_changes
from backend.analytics.query_engine import evidence_summary
from backend.data.ingestion import REPORTS
from backend.utils.helpers import excel_safe


def spreadsheet(frame, sources=()):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Report data"

    def write_rows(worksheet, rows):
        for row in rows:
            worksheet.append(row)
            for cell in worksheet[worksheet.max_row]:
                if cell.data_type == "f":
                    cell.data_type = "s"

    frame = frame.astype(object).where(pd.notna(frame), None)
    write_rows(sheet, [list(map(str, frame.columns))])
    write_rows(sheet, frame.itertuples(index=False, name=None))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    if sources:
        provenance = workbook.create_sheet("Source")
        write_rows(provenance, [("Workbook", "Worksheet", "Business date", "Date evidence")])
        write_rows(provenance, [(source.path.name, source.report.sheet, source.day, source.report.date_source)
                                for source in sources])
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def csv_data(frame):
    safe = frame.map(excel_safe)
    safe.columns = [excel_safe(str(column)) for column in safe.columns]
    return safe.to_csv(index=False).encode("utf-8-sig")


def query_csv(answer):
    details = answer.data.copy()
    if details.empty:
        details = pd.DataFrame({"Finding": answer.evidence})
    details.insert(0, "Source", " | ".join(source.reference for source in answer.sources))
    return csv_data(details)


def briefing(selected, start, end):
    by_day = defaultdict(dict)
    for source in selected:
        by_day[source.day][source.key] = source
    blocks = [("Business date range", [f"{start} to {end}."])]
    for day, scope in sorted(by_day.items()):
        facts = evidence_summary(scope)
        facts.extend("Source: " + source.reference for source in scope.values())
        blocks.append((str(day), facts))
    if not by_day:
        blocks.append(("Availability", ["No dated reports were available for the selected range."]))
    changes = []
    for key, spec in REPORTS.items():
        for before, after, change in significant_changes(selected, key):
            changes.append(f"{spec.label}: {change:+.1%} from {before} to {after}.")
    if changes:
        blocks.append(("Day-to-day changes of at least 20%", changes))
    return blocks


def briefing_text(blocks):
    return ("Sands Point Hotel — Executive Briefing\n\n" +
            "\n\n".join(title + "\n" + "\n".join(facts) for title, facts in blocks)).encode("utf-8")


def briefing_pdf(blocks):
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#172F38")
    elements = [Paragraph("Sands Point Hotel", styles["Title"]),
                Paragraph("Executive Briefing", styles["Heading2"])]
    for title, facts in blocks:
        elements.append(Paragraph(escape(title), styles["Heading2"]))
        for fact in facts:
            elements.append(Paragraph(escape(fact), styles["BodyText"]))
        elements.append(Spacer(1, 0.12 * inch))
    target = BytesIO()
    document = SimpleDocTemplate(target, title="Sands Point Hotel - Executive Briefing",
                                 leftMargin=0.72 * inch, rightMargin=0.72 * inch)
    document.build(elements)
    return target.getvalue()
