"""Compatibility imports for existing scripts that use the first release API."""

from pathlib import Path
import re

from backend.analytics.metrics import amount_by, financial_rows, in_house_count, status_counts
from backend.data.ingestion import REPORTS, Issue, Report, ReportSpec, load_report, save_version
from backend.utils.helpers import clean_text, parse_date, parse_number


def version_paths(raw_dir: Path, key: str) -> list[Path]:
    versions = sorted((raw_dir / "versions" / key).glob("*/*.xlsx"),
                      key=lambda path: path.parent.name, reverse=True)
    stem = REPORTS[key].filename_stem.casefold()
    originals = [
        path for path in raw_dir.glob("*.xlsx")
        if path.is_file() and re.fullmatch(
            re.escape(stem) + r"(?:_\d{4}-\d{2}-\d{2})?", path.stem.casefold()
        )
    ]
    return versions + sorted(originals, reverse=True)
