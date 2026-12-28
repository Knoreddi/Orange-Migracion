"""Deterministic extraction of the issue table from Jira HTML mail."""
import re

from bs4 import BeautifulSoup

from .models import Extraction, IssueTable


class ExtractionError(ValueError):
    pass


SIGNALS = {"issue key": 4, "key": 3, "issue": 3, "summary": 3, "status": 2, "assignee": 2,
           "priority": 1, "type": 1, "updated": 1, "created": 1, "resolution": 1}
KEY = re.compile(r"\b[A-Z][A-Z0-9_]+-\d+\b", re.I)


def _direct_cells(row):
    # Nested layout tables must never contribute their cells to a parent row.
    return row.find_all(["td", "th"], recursive=False)


def _text(cell):
    return cell.get_text(" ", strip=True)


def _rows(table):
    return [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]


def find_issue_tables(html: str) -> list[IssueTable]:
    soup = BeautifulSoup(html or "", "html.parser")
    candidates = []
    for index, table in enumerate(soup.find_all("table")):
        rows = _rows(table)
        if not rows:
            continue
        best = None
        for pos, row in enumerate(rows[:6]):
            cells = _direct_cells(row)
            headers = tuple(_text(c) for c in cells)
            normalized = [re.sub(r"\s+", " ", h.casefold()).strip() for h in headers]
            matched = {h for h in normalized if h in SIGNALS}
            if len(matched) < 2 or not ({"key", "issue key", "issue", "summary"} & matched):
                continue
            score = sum(SIGNALS[h] for h in matched) + (2 if any(c.name == "th" for c in cells) else 0)
            if best is None or score > best[0]:
                best = (score, pos, headers, normalized)
        if best is None:
            continue
        score, header_pos, headers, normalized = best
        issue_rows = []
        for row in rows[header_pos + 1:]:
            cells = _direct_cells(row)
            if not cells or all(c.name == "th" for c in cells):
                continue
            values = tuple(_text(c) for c in cells)
            if len(values) != len(headers) or not any(values):
                continue
            if any(re.sub(r"\s+", " ", v.casefold()).strip() == n for v, n in zip(values, normalized)) and values == headers:
                continue
            key_positions = [i for i, h in enumerate(normalized) if h in ("key", "issue key", "issue")]
            if key_positions and not any(KEY.search(values[i]) for i in key_positions):
                continue
            if not key_positions and not any(KEY.search(v) for v in values):
                continue
            issue_rows.append(values)
        if issue_rows:
            candidates.append(IssueTable(headers, tuple(issue_rows), score, index))
    return sorted(candidates, key=lambda c: (-c.score, -len(c.rows), c.index))


def extract(html: str, max_rows: int = 4, table_index: int | None = None) -> Extraction:
    candidates = find_issue_tables(html)
    if not candidates:
        raise ExtractionError("No Jira issue table with recognizable headers and issue rows was found.")
    if table_index is None:
        if len(candidates) > 1 and candidates[0].score == candidates[1].score:
            raise ExtractionError("Multiple issue tables are equally likely. Select a table in the preview.")
        table = candidates[0]
    else:
        table = next((t for t in candidates if t.index == table_index), None)
        if table is None:
            raise ExtractionError("The selected issue table is unavailable.")
    return Extraction(table, table.rows[:max_rows])
