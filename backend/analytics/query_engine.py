"""Allowlisted natural-language report queries backed by Python calculations."""

from dataclasses import dataclass, field
from datetime import date, datetime
import re

import pandas as pd

from backend.analytics.metrics import (
    amount_by, distinct_reservations, financial_rows, in_house_count, report_amount,
    room_type_amounts, status_counts,
)
from backend.data.ingestion import REPORTS
from backend.utils.helpers import money

INTENTS = {
    "sales_total": "Total POS sales",
    "sales_category": "POS sales by category",
    "sales_pos": "POS sales by point of sale",
    "rooms_total": "Total reported room amount",
    "rooms_type": "Room amounts by room type and highest room type",
    "reservations_status": "Reservation status breakdown",
    "reservations_top": "Reservations with the highest reported charges",
    "reservations_count": "Number of distinct reservations",
    "occupancy_status": "Occupancy status breakdown",
    "in_house": "Rooms marked In House",
    "quality": "Data inconsistencies and validation findings",
    "compare": "Compare POS sales and reported room amounts side by side",
    "summary": "Business-date briefing and management observations",
    "unsupported": "Unavailable data, accounting metrics, or requests outside the listed intents",
}


@dataclass(frozen=True)
class Plan:
    intent: str
    day: date | None = None
    limit: int = 5


@dataclass
class Answer:
    title: str
    evidence: list[str]
    sources: list = field(default_factory=list)
    data: pd.DataFrame = field(default_factory=pd.DataFrame)
    chart: tuple[str, str] | None = None


MONTH = (r"January|February|March|April|May|June|July|August|September|October|"
         r"November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec")
DATE_PATTERNS = (
    (r"\b\d{4}-\d{2}-\d{2}\b", ("%Y-%m-%d",)),
    (r"\b\d{1,2}/\d{1,2}/\d{4}\b", ("%m/%d/%Y",)),
    (rf"\b(?:{MONTH})\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s+\d{{4}}\b", ("%B %d %Y", "%b %d %Y")),
    (rf"\b\d{{1,2}}\s+(?:{MONTH})\s+\d{{4}}\b", ("%d %B %Y", "%d %b %Y")),
)


def dates_in_question(question):
    dates = set()
    for pattern, formats in DATE_PATTERNS:
        for match in re.finditer(pattern, question, flags=re.IGNORECASE):
            cleaned = re.sub(r"(?<=\d)(st|nd|rd|th)\b|,", "", match[0], flags=re.IGNORECASE)
            cleaned = re.sub(r"\bSept\b", "Sep", cleaned, flags=re.IGNORECASE)
            for fmt in formats:
                try:
                    dates.add(datetime.strptime(cleaned, fmt).date())
                    break
                except ValueError:
                    continue
            else:
                raise ValueError("That date is invalid. Enter the business date as YYYY-MM-DD.")
    return dates


def infer(question, previous=None):
    text = " ".join(question.casefold().split())
    dates = dates_in_question(question)
    if len(dates) > 1:
        raise ValueError("Ask about one business date at a time. Use the Dashboard for date-range comparisons.")
    if re.search(r"\b(today|yesterday|tomorrow|last week|last month|this week|this month)\b", text):
        raise ValueError("Please give the exact business date in YYYY-MM-DD format.")
    day = next(iter(dates), previous.day if previous else None)
    limit_match = re.search(r"\b(?:top|show)\s+(\d+)\b", text)
    limit = int(limit_match[1]) if limit_match else 5
    if not 1 <= limit <= 25:
        raise ValueError("Choose between 1 and 25 reservations.")
    if re.search(r"\b(revpar|adr|inventory|profit|margin|forecast|cashier|tax rate|"
                 r"payroll|budget|labor|combined revenue|total hotel revenue)\b", text) or (
        "occupancy" in text and any(word in text for word in ("%", "percentage", "rate"))
    ):
        return Plan("unsupported", day, limit)
    if re.search(r"\b(inconsistenc\w*|anomal\w*|quality|duplicate\w*|validation|conflict\w*)\b", text):
        intent = "quality"
    elif "compare" in text and ("sales" in text or "room" in text):
        intent = "compare"
    elif re.search(r"\b(summar\w*|observations|briefing|insights|overview)\b", text):
        intent = "summary"
    elif ("reservation" in text or "booking" in text) and re.search(r"\b(highest|top|charges|expensive)\b", text):
        intent = "reservations_top"
    elif ("reservation" in text or "booking" in text) and "status" in text:
        intent = "reservations_status"
    elif "reservation" in text and re.search(r"\b(count|many|number|total)\b", text):
        intent = "reservations_count"
    elif re.search(r"\b(in house|in-house|occupied rooms|rooms occupied)\b", text):
        intent = "in_house"
    elif "occupancy" in text and re.search(r"\b(status|breakdown|statistics|show)\b", text):
        intent = "occupancy_status"
    elif "room type" in text and re.search(r"\b(revenue|amount|most|top|highest|breakdown)\b", text):
        intent = "rooms_type"
    elif re.search(r"\b(room revenue|room amounts?|room charges)\b", text) or (
        re.search(r"\b(lodging|accommodations?|overnight stays?)\b", text)
        and re.search(r"\b(brought in|bring in|revenue|amounts?|charges|earn\w*|how much)\b", text)
    ):
        intent = "rooms_total"
    elif re.search(r"\b(pos|sales|point of sale)\b", text):
        if re.search(r"\b(categor\w*|department\w*)\b", text):
            intent = "sales_category"
        elif re.search(r"\b(by pos|pos points?|points? of sale|outlet\w*)\b", text):
            intent = "sales_pos"
        else:
            intent = "sales_total"
    elif previous and (dates or text.startswith(("how about", "and ", "what about"))):
        intent = previous.intent
    else:
        intent = "unsupported"
    return Plan(intent, day, limit)


def metric_table(series, category, measure):
    return series.rename_axis(category).rename(measure).reset_index()


def evidence_summary(sources):
    facts = []
    sales = sources.get("sales")
    if (value := report_amount(sales)) is not None:
        facts.append(f"POS sales totaled {money(value)} after discounts and including reported tax.")
        best = amount_by(financial_rows(sales.report, "sales"), "Category Name", "Shift Total")
        if not best.empty:
            leaders = ", ".join(str(name) for name in best.index[best.eq(best.iloc[0])])
            facts.append(f"The highest POS category total was {money(best.iloc[0])} ({leaders}).")
    rooms = sources.get("rooms")
    if (value := report_amount(rooms)) is not None:
        facts.append(f"The Room Revenue Amount column totaled {money(value)}. Its accounting basis and currency are unspecified.")
        best = room_type_amounts(rooms)
        leaders = ", ".join(str(name) for name in best.index[best.eq(best.iloc[0])])
        facts.append(f"The highest room-type amount was {money(best.iloc[0])} ({leaders}).")
    if (count := distinct_reservations(rooms)) is not None:
        facts.append(f"The Room Revenue workbook listed {count:,} distinct reservation IDs.")
    if (occupancy := sources.get("occupancy")) and (count := in_house_count(occupancy.report)) is not None:
        facts.append(f"The Occupancy Statistics workbook listed {count:,} distinct rooms marked In House.")
    missing = [spec.label for key, spec in REPORTS.items() if key not in sources]
    if missing:
        facts.append("Reports unavailable for this business date: " + ", ".join(missing) + ".")
    unverified = [REPORTS[key].label for key, source in sources.items()
                  if ((key in ("sales", "rooms") and report_amount(source) is None)
                      or (key == "occupancy" and in_house_count(source.report) is None))]
    if unverified:
        facts.append("A headline figure is unavailable for: " + ", ".join(unverified) + ".")
    issues = sum(len(source.report.issues) for source in sources.values())
    facts.append(f"Validation flagged {issues:,} workbook findings in the available reports.")
    return facts


def run_query(catalog, plan, default_day=None):
    intent = plan.intent
    day = plan.day or default_day or (catalog.dates[-1] if catalog.dates else None)
    if intent == "unsupported":
        return Answer("Data not available",
                      ["Ask about POS sales, room amounts, reservations, occupancy statuses, or data quality. "
                       "An occupancy percentage requires a confirmed hotel room inventory."])
    if day is None:
        return Answer("Business date unavailable", ["Add a supported workbook with a business date."])
    scope = {key: source for (key, date_key), source in catalog.active.items() if date_key == day}
    title = f"{INTENTS[intent]} · {day}"
    if intent == "quality":
        candidates = [source for source in catalog.sources if source.day == day or source.day is None]
        rows = []
        for source in candidates:
            rows.extend((source.path.name, issue.check, issue.row, issue.column, issue.detail)
                        for issue in source.report.issues)
            rows.extend((source.path.name, source.selection, None, "", detail)
                        for detail in [source.report.error, *source.report.notes] if detail)
            if source.selection not in ("Included", "Needs review"):
                rows.append((source.path.name, source.selection, None, "", "Excluded from analytics."))
        missing = [spec.label for key, spec in REPORTS.items() if key not in scope]
        return Answer(title, [f"{len(rows):,} validation or discovery findings."
                              + (" Missing reports: " + ", ".join(missing) + "." if missing else "")],
                      candidates, pd.DataFrame(rows, columns=["Workbook", "Check", "Excel row", "Column", "Detail"]))
    if not scope:
        return Answer(title, ["No supported reports are available for that business date."])
    if intent == "summary":
        return Answer(title, evidence_summary(scope), list(scope.values()))
    if intent == "compare":
        rows = []
        for key, label in (("sales", "POS Shift Total"), ("rooms", "Reported Room Amount")):
            value = report_amount(scope.get(key))
            rows.append((label, value))
        facts = [f"{label}: {money(value) if value is not None else 'unavailable'}." for label, value in rows]
        facts.append("The figures retain their own report scope. The Room Revenue workbook leaves its accounting basis unspecified.")
        return Answer(title, facts, [scope[key] for key in ("sales", "rooms") if key in scope],
                      pd.DataFrame(rows, columns=["Report basis", "Amount"], dtype=object))
    key = ("sales" if intent.startswith("sales") else
           "occupancy" if intent in ("occupancy_status", "in_house") else "rooms")
    source = scope.get(key)
    if source is None:
        return Answer(title, [f"The {REPORTS[key].label} workbook is unavailable for this date."])
    report = source.report
    sources = [source]
    if intent == "reservations_count":
        count = distinct_reservations(source)
        detail = (f"The workbook lists {count:,} distinct reservation IDs." if count is not None
                  else "Some reservation IDs are blank, so a complete count is unavailable.")
        return Answer(title, [detail], sources)
    if intent == "in_house":
        count = in_house_count(report)
        detail = (f"{count:,} distinct rooms are explicitly marked In House." if count is not None
                  else "Missing or conflicting room statuses make the count unavailable.")
        return Answer(title, [detail], sources)
    if intent in ("occupancy_status", "reservations_status"):
        column = "Status" if key == "occupancy" else "Res Status"
        values = status_counts(report, column, None if key == "occupancy" else "Res")
        measure = "Records" if key == "occupancy" else "Distinct reservation IDs"
        detail = ", ".join(f"{label}: {count:,}" for label, count in values.items())
        facts = [f"{measure} by reported status: {detail or 'unavailable' }."]
        if key == "rooms" and any(issue.check == "Repeated identifier" for issue in report.issues):
            facts.append("A reservation ID can appear in more than one status group.")
        return Answer(title, facts, sources, metric_table(values, column, measure), (column, measure))

    value = report_amount(source)
    if value is None:
        return Answer(title, ["Validation findings make a complete financial result unavailable."], sources)
    measure = "Shift Total" if key == "sales" else "Reported Amount"
    scope_note = ("POS figures are after reported discounts and include reported tax." if key == "sales"
                  else "The Room Revenue workbook leaves currency and accounting basis unspecified.")
    if intent in ("sales_total", "rooms_total"):
        return Answer(title, [f"{measure}: {money(value)}.", scope_note], sources)
    rows = financial_rows(report, key)
    if intent == "reservations_top":
        data = rows[["Res", "Room Type", "Res Status", "Amount"]].sort_values(
            "Amount", ascending=False, kind="stable"
        ).head(plan.limit).rename(columns={"Amount": measure})
        return Answer(title, [f"Showing {len(data)} reservations ranked by reported Amount.", scope_note],
                      sources, data.reset_index(drop=True))
    category = {"sales_category": "Category Name", "sales_pos": "POS Point", "rooms_type": "Room Type"}[intent]
    values = room_type_amounts(source) if key == "rooms" else amount_by(rows, category, "Shift Total")
    leaders = ", ".join(str(name) for name in values.index[values.eq(values.iloc[0])])
    return Answer(title, [f"The highest {category.lower()} total was {money(values.iloc[0])} ({leaders}).",
                          f"The workbook total was {money(value)}.", scope_note],
                  sources, metric_table(values, category, measure), (category, measure))
