"""Create in-memory spreadsheets, briefings, visual bundles, and downloads."""

from collections import defaultdict
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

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

def visuals_html(charts, start, end):
    sections = []
    for index, chart in enumerate(charts):
        figure = chart.figure.to_html(full_html=False, include_plotlyjs=index == 0,
                                      config={"displaylogo": False, "responsive": True})
        caption = f"<p>{escape(chart.caption)}</p>" if chart.caption else ""
        sections.append(f"<section><h2>{escape(chart.title)}</h2>{caption}{figure}</section>")
    business_dates = str(start) if start == end else f"{start} to {end}"
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sands Point Hotel | Dashboard Visuals</title>
<style>
body {{ max-width: 940px; margin: 36px auto; padding: 0 20px; color: #172f38;
        font-family: system-ui, sans-serif; background: #f4f7f7; }}
section {{ margin: 24px 0; padding: 18px; border: 1px solid #dbe5e5;
           border-radius: 10px; background: white; break-inside: avoid; }}
h1, h2 {{ margin: 0 0 8px; }}
p {{ margin: 0 0 12px; color: #48616a; }}
@media print {{ body {{ margin: 0; padding: 0; background: white; }} }}
</style>
</head>
<body>
<h1>Sands Point Hotel | Dashboard Visuals</h1>
<p>Business dates · {escape(business_dates)}</p>
{''.join(sections)}
</body>
</html>
"""
    return document.encode("utf-8")


def export_zip(files):
    target = BytesIO()
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        for filename, data in files:
            archive.writestr(filename, data)
    return target.getvalue()
