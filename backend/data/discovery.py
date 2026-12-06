"""Find and select supported workbooks without combining overlapping versions."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from pathlib import Path
import re

from backend.data.ingestion import REPORTS, Report, inspect_report


@dataclass
class Source:
    key: str | None
    path: Path
    report: Report
    fingerprint: str = ""
    modified: int = 0
    managed_upload: bool = False
    selection: str = ""

    @property
    def day(self) -> date | None:
        return self.report.business_date

    @property
    def usable(self):
        return self.key is not None and not self.report.error and not self.report.data.empty

    @property
    def reference(self):
        suffix = f" / {self.report.sheet}" if self.report.sheet else ""
        day = f"{self.day} ({self.report.date_source.lower()})" if self.day else "Business date unavailable"
        return f"{self.path.name}{suffix} · {day}"


@dataclass
class Catalog:
    sources: list[Source] = field(default_factory=list)
    active: dict[tuple[str, date], Source] = field(default_factory=dict)
    error: str = ""

    @property
    def dates(self) -> list[date]:
        return sorted({day for _, day in self.active})

    def select(self, start: date, end: date):
        return sorted(
            (source for (_, day), source in self.active.items() if start <= day <= end),
            key=lambda source: (source.day, source.key),
        )


def filename_hint(filename):
    def normalized(value):
        return re.sub(r"[^a-z0-9]", "", value.casefold())

    stem = normalized(Path(filename).stem)
    return next((key for key, spec in REPORTS.items()
                 if stem.startswith(normalized(spec.filename_stem))), None)


def discover(raw_dir: Path, inspector=inspect_report) -> Catalog:
    catalog = Catalog()
    try:
        paths = sorted(path for path in raw_dir.rglob("*") if path.is_file()
                       and path.suffix.casefold() == ".xlsx" and not path.name.startswith("~$"))
    except OSError as exc:
        catalog.error = f"Unable to scan data/raw. {exc}"
        return catalog

    by_content = defaultdict(list)
    for path in paths:
        relative = path.relative_to(raw_dir)
        under_versions = len(relative.parts) >= 3 and relative.parts[0] == "versions"
        hint = relative.parts[1] if under_versions else filename_hint(path.name)
        hint = hint if hint in REPORTS else None
        try:
            content = path.read_bytes()
            modified = path.stat().st_mtime_ns
            fingerprint = sha256(content).hexdigest()
            key, report = inspector(content, path.name, hint)
        except OSError as exc:
            catalog.sources.append(Source(hint, path, Report(filename=path.name, error=str(exc)),
                                          selection="Unreadable"))
            continue
        source = Source(key, path, report, fingerprint, modified, under_versions)
        catalog.sources.append(source)
        if not source.usable:
            source.selection = "Needs review"
        elif source.day is None:
            source.selection = "Business date unavailable"
        else:
            by_content[(source.key, source.fingerprint)].append(source)

    versions = defaultdict(list)
    for matches in by_content.values():
        if len({source.day for source in matches}) > 1:
            for source in matches:
                source.selection = "Identical file assigned conflicting dates"
            continue
        ordered = sorted(matches, key=priority, reverse=True)
        preferred, *duplicates = ordered
        for source in duplicates:
            source.selection = "Duplicate workbook"
        versions[(preferred.key, preferred.day)].append(preferred)

    for slot, matches in versions.items():
        selected, *other_versions = sorted(matches, key=priority, reverse=True)
        selected.selection = "Included"
        catalog.active[slot] = selected
        for source in other_versions:
            source.selection = "Other version for this date"
    return catalog


def priority(source):
    return source.managed_upload, source.modified, str(source.path).casefold()


def coverage(selected, start, end):
    """Report gaps on observed business dates, plus absent report types."""
    dates = sorted({source.day for source in selected})
    if not dates:
        return {start: list(REPORTS)}
    by_date = {(source.day, source.key) for source in selected}
    return {
        day: missing for day in dates
        if (missing := [key for key in REPORTS if (day, key) not in by_date])
    }
