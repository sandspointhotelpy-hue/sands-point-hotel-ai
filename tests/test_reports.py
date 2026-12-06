from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from openpyxl import load_workbook
import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest

from backend.agents.management_agent import respond
from backend.analytics.metrics import (
    amount_by, financial_rows, in_house_count, report_amount, significant_changes, status_counts,
)
from backend.analytics.visualizations import bar
from backend.data.discovery import discover
from backend.data.ingestion import REPORTS, load_report, read_worksheet, save_version
from backend.exports.report_generator import briefing, briefing_pdf, briefing_text, query_csv, spreadsheet
from backend.llm.ollama_client import Ollama, OllamaError
from pages.report_explorer import filter_rows

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DAY = date(2026, 9, 1)
NEXT_DAY = date(2026, 9, 2)


def original(key):
    return RAW / f"{REPORTS[key].filename_stem}_{DAY}.xlsx"


class ActualWorkbookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(original(key).is_file() for key in REPORTS):
            raise unittest.SkipTest("The three original hotel workbooks must be present in data/raw.")
        cls.catalog = discover(RAW)
        cls.reports = {key: cls.catalog.active[key, DAY].report for key in REPORTS}

        cls.reference = {}
        for key in REPORTS:
            workbook = load_workbook(original(key), read_only=True, data_only=True)
            header, *rows = workbook.active.values
            cls.reference[key] = [dict(zip(header, row)) for row in rows]
            workbook.close()
        cls.sales_total = sum(Decimal(str(row["Shift Total"])) for row in cls.reference["sales"])
        cls.sales_amount = sum(Decimal(str(row["Amount"])) for row in cls.reference["sales"])
        cls.rooms_amount = sum(Decimal(str(row["Amount"])) for row in cls.reference["rooms"])
        cls.sales_display = f"{cls.sales_total:,.2f}"
        cls.rooms_display = f"{cls.rooms_amount:,.2f}"
        cls.occupancy_statuses = Counter(row["Status"] for row in cls.reference["occupancy"])
        cls.in_house = len({row["Room#"] for row in cls.reference["occupancy"]
                            if row["Status"] == "In House"})
        cls.reservations = len({row["Res"] for row in cls.reference["rooms"]})
        by_type = defaultdict(Decimal)
        for row in cls.reference["rooms"]:
            by_type[row["Room Type"]] += Decimal(str(row["Amount"]))
        cls.leading_type = max(by_type, key=by_type.get)

    def test_original_columns_and_totals(self):
        for key in REPORTS:
            report = self.reports[key]
            self.assertEqual(tuple(report.data.columns), REPORTS[key].columns)
            self.assertEqual(len(report.data), len(self.reference[key]))
            self.assertEqual(report.date_source, "Filename")
            self.assertFalse(report.issues)
        sales = financial_rows(self.reports["sales"], "sales")
        self.assertEqual(sales["Amount"].sum(), self.sales_amount)
        self.assertEqual(sales["Shift Total"].sum(), self.sales_total)
        self.assertEqual(report_amount(self.catalog.active["rooms", DAY]), self.rooms_amount)
        self.assertEqual(in_house_count(self.reports["occupancy"]), self.in_house)
        self.assertEqual(status_counts(self.reports["occupancy"], "Status").to_dict(),
                         self.occupancy_statuses)
        for group in ("Category Name", "POS Point"):
            self.assertEqual(amount_by(sales, group, "Shift Total").sum(), self.sales_total)

    def test_validation_preserves_source_row_numbers(self):
        with BytesIO(original("rooms").read_bytes()) as raw, BytesIO() as modified:
            workbook = load_workbook(raw)
            sheet = workbook.active
            sheet["I2"] = "bad amount"
            sheet["F3"] = "bad date"
            sheet["C4"] = None
            sheet.append([cell.value for cell in sheet[5]])
            workbook.save(modified)
            workbook.close()
            report = load_report(modified.getvalue(), "review.xlsx", "rooms")
        issues = {(item.check, item.column, item.row) for item in report.issues}
        self.assertTrue({
            ("Invalid numerical value", "Amount", 2),
            ("Invalid date", "Check In", 3),
            ("Missing value", "Guest Name", 4),
            ("Duplicate record", "All fields", 37),
            ("Repeated identifier", "Res", 37),
        }.issubset(issues))
        self.assertTrue(financial_rows(report, "rooms").empty)
        wrong = load_report(original("sales").read_bytes(), "Rooms.xlsx", "rooms")
        self.assertIn("Unexpected column structure", wrong.error)

    def test_discovery_dates_dedup_and_original_bytes(self):
        with TemporaryDirectory() as temp:
            raw = Path(temp)
            rooms = raw / original("rooms").name
            copy2(original("rooms"), rooms)
            data = rooms.read_bytes()
            saved = save_version(raw, "rooms", rooms.name, data)
            renamed = raw / "renamed-workbook_2026-09-02.xlsx"
            renamed.write_bytes(data)
            conflicted = discover(raw)
            self.assertFalse(conflicted.active)
            self.assertTrue(all("conflicting dates" in source.selection for source in conflicted.sources))

            # Keep every original data value and write an explicit date to a temporary workbook.
            workbook = load_workbook(renamed)
            sheet = workbook.active
            sheet.insert_rows(1)
            sheet["A1"], sheet["B1"] = "Business Date", NEXT_DAY
            workbook.create_sheet("Export notes")["A1"] = "Worksheet note"
            workbook.save(renamed)
            workbook.close()

            catalog = discover(raw)
            self.assertEqual(catalog.dates, [DAY, NEXT_DAY])
            self.assertEqual(catalog.active["rooms", DAY].path, saved)
            self.assertEqual(catalog.active["rooms", NEXT_DAY].report.date_source, "Labeled workbook field")
            self.assertEqual(catalog.active["rooms", NEXT_DAY].report.header_row, 2)
            self.assertEqual(catalog.active["rooms", NEXT_DAY].report.worksheets[-1], "Export notes")
            self.assertEqual(len(catalog.select(DAY, NEXT_DAY)), 2)
            self.assertEqual(len(catalog.select(NEXT_DAY, NEXT_DAY)), 1)
            self.assertEqual(len(significant_changes(catalog.select(DAY, NEXT_DAY), "rooms")), 0)
            with patch("backend.data.discovery.discover", return_value=catalog):
                app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
                self.assertFalse(app.exception)
                self.assertEqual(len(app.get("plotly_chart")), 3)
                filtered = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
                filtered.session_state["business_date_range"] = (NEXT_DAY, NEXT_DAY)
                filtered.run()
                self.assertFalse(filtered.exception)
                self.assertEqual(len(filtered.get("plotly_chart")), 2)
            self.assertEqual(rooms.read_bytes(), data)
            self.assertEqual(saved.read_bytes(), data)

    def test_assistant_examples_and_unavailable_data(self):
        examples = [
            ("What was our total room revenue?", self.rooms_display),
            ("Tell me what lodging brought in.", self.rooms_display),
            ("What did our overnight stays bring in?", self.rooms_display),
            ("Which room type generated the most revenue?", self.leading_type),
            ("Show daily sales by category.", self.sales_display),
            ("What is the occupancy status breakdown?", f"In House: {self.occupancy_statuses['In House']:,}"),
            ("Which reservations have the highest charges?", "5 reservations"),
            ("Summarize the reports for September 1, 2026.", f"{self.reservations:,} distinct"),
            ("What data inconsistencies exist?", "0 validation"),
            ("Compare room revenue and daily sales.", self.rooms_display),
        ]
        for question, expected in examples:
            with self.subTest(question=question):
                answer, _, _ = respond(self.catalog, question)
                self.assertIn(expected, " ".join(answer.evidence))
                self.assertTrue(answer.sources)
                self.assertIn(str(DAY), answer.title)
        _, plan, _ = respond(self.catalog, examples[0][0])
        followup, _, _ = respond(self.catalog, "What about September 2, 2026?", previous=plan)
        self.assertIn("No supported reports", followup.evidence[0])
        blocked, _, _ = respond(self.catalog, "What is the occupancy rate?")
        self.assertIn("confirmed hotel room inventory", blocked.evidence[0])

    def test_ollama_result_validation_and_failure(self):
        client = Mock()
        client.chat_json.side_effect = [
            {"intent": "rooms_total", "limit": 5}, {"paragraph_order": [1, 0]}
        ]
        answer, _, note = respond(self.catalog, "Tell me what lodging brought in.",
                                  client=client, model="local-test")
        self.assertEqual(note, "")
        self.assertEqual(client.chat_json.call_count, 2)
        self.assertIn(self.rooms_display, answer.evidence[1])

        client.chat_json.side_effect = OllamaError("Timed out")
        answer, _, note = respond(self.catalog, "What was our total room revenue?",
                                  client=client, model="local-test")
        self.assertIn("Python interpreted", note)
        self.assertIn(self.rooms_display, answer.evidence[0])

        client.chat_json.side_effect = None
        client.chat_json.return_value = {"intent": "execute_python", "limit": 5}
        answer, _, note = respond(self.catalog, "Show daily sales by category.",
                                  client=client, model="local-test")
        self.assertIn("Python interpreted", note)
        self.assertIn(self.sales_display, " ".join(answer.evidence))

    def test_plotly_and_exports_use_verified_values(self):
        answer, _, _ = respond(self.catalog, "Show daily sales by category.")
        chart = bar(answer.data, *answer.chart, "sales")
        self.assertAlmostEqual(sum(chart.data[0].x), float(self.sales_total))
        csv = query_csv(answer).decode("utf-8-sig")
        self.assertIn(original("sales").name, csv)
        self.assertIn(str(self.reference["sales"][0]["Category Name"]), csv)
        source = self.catalog.active["rooms", DAY]
        frame = read_worksheet(source.path.read_bytes(), source.report.sheet)
        filtered = filter_rows(frame, column="Room Type", contains=self.leading_type, sort="Amount", descending=True)
        self.assertEqual(len(filtered), sum(row["Room Type"] == self.leading_type
                                                   for row in self.reference["rooms"]))
        with BytesIO(spreadsheet(filtered, [source])) as content:
            workbook = load_workbook(content, read_only=True)
            self.assertEqual(workbook.active.max_row, len(filtered) + 1)
            self.assertIn("Source", workbook.sheetnames)
            workbook.close()
        blocks = briefing(self.catalog.select(DAY, DAY), DAY, DAY)
        self.assertTrue(briefing_pdf(blocks).startswith(b"%PDF"))
        self.assertIn(self.sales_display.encode(), briefing_text(blocks))

    def test_download_menu_packages_only_selected_items(self):
        screen = """from datetime import date
from pathlib import Path
from backend.data.discovery import discover
from pages.reports_exports import reports_exports
from streamlit import session_state

day = session_state["test_day"]
catalog = discover(Path(session_state["test_raw"]))
reports_exports(catalog.select(day, day), day, day)
"""
        app = AppTest.from_string(screen, default_timeout=20)
        app.session_state["test_day"] = DAY
        app.session_state["test_raw"] = str(RAW)
        with patch("pages.reports_exports.st.download_button", wraps=st.download_button) as download:
            app.run()
            self.assertFalse(app.exception)
            self.assertFalse(app.dataframe)
            self.assertTrue(download.call_args.kwargs["disabled"])
            self.assertTrue(app.checkbox(key="export_chart_Historical Trends").proto.disabled)

            app.checkbox(key="export_chart_Sales by Category").check().run()
            self.assertFalse(app.exception)
            _, html, filename, mime = download.call_args.args
            self.assertEqual(mime, "text/html")
            self.assertTrue(filename.endswith(".html"))
            self.assertIn(b"<h2>Sales by Category</h2>", html)
            self.assertNotIn(b"<h2>Occupancy Status</h2>", html)

            app.checkbox(key="export_briefing_pdf").check()
            app.checkbox(key="export_chart_Occupancy Status").check().run()
            self.assertFalse(app.exception)
            _, payload, filename, mime = download.call_args.args
            self.assertEqual(mime, "application/zip")
            self.assertTrue(filename.endswith(".zip"))
            with ZipFile(BytesIO(payload)) as archive:
                pdf = f"sands-point-briefing-{DAY}.pdf"
                visuals = f"sands-point-visuals-{DAY}.html"
                self.assertEqual(archive.namelist(), [pdf, visuals])
                self.assertTrue(archive.read(pdf).startswith(b"%PDF"))
                charts = archive.read(visuals)
                self.assertIn(b"<h2>Sales by Category</h2>", charts)
                self.assertIn(b"<h2>Occupancy Status</h2>", charts)
                self.assertNotIn(b"<h2>Room Revenue by Room Type</h2>", charts)

    def test_dashboard_streamlit(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        self.assertFalse(app.exception)
        self.assertEqual([metric.value for metric in app.metric], [self.sales_display, self.rooms_display,
                          str(self.reservations), str(self.in_house)])
        self.assertEqual(len(app.get("plotly_chart")), 5)


class MissingDataTests(unittest.TestCase):
    def test_missing_reports_and_invalid_workbook(self):
        self.assertEqual(load_report(b"not Excel", "broken.xlsx", "sales").status, "Could not process")
        with TemporaryDirectory() as temp, patch("backend.data.discovery.discover") as mock:
            mock.return_value = discover(Path(temp))
            app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
            self.assertFalse(app.exception)
            self.assertFalse(app.metric)
            self.assertIn("No dated reports", app.info[0].value)

    def test_ollama_availability_and_remote_configuration(self):
        client = Ollama("http://127.0.0.1:11434", "", 2)
        with patch.object(Ollama, "request", return_value={"models": []}):
            with self.assertRaisesRegex(OllamaError, "No local model"):
                client.available_model()
        with patch.dict("os.environ", {"OLLAMA_URL": "https://example.com"}):
            with self.assertRaisesRegex(OllamaError, "loopback"):
                Ollama.from_env(ROOT)


if __name__ == "__main__":
    unittest.main()
