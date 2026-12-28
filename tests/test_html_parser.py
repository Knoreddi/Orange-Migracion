import pytest

from src.email_templates import build_test_email
from src.jira_subscription_parser import ExtractionError, extract, find_issue_tables
from src.models import Message


def fixture(n=5):
    rows = "".join(f"<tr><td>OBDTA-{i}</td><td>Summary {i}</td><td>Open</td><td>Alice</td></tr>" for i in range(1, n + 1))
    return f"<table><tr><th>Issue Key</th><th>Summary</th><th>Status</th><th>Assignee</th></tr>{rows}</table>"


def test_first_four_real_issue_rows():
    result = extract(fixture())
    assert len(result.table.rows) == 5
    assert [r[0] for r in result.selected] == [f"OBDTA-{i}" for i in range(1, 5)]
    assert result.selected[0] == ("OBDTA-1", "Summary 1", "Open", "Alice")


def test_fewer_rows_and_nested_layout():
    html = f"<table><tr><td>Header</td></tr><tr><td>{fixture(2)}</td></tr></table>"
    result = extract(html)
    assert len(result.selected) == 2
    assert result.table.headers == ("Issue Key", "Summary", "Status", "Assignee")


@pytest.mark.parametrize("html", ["", "<table><tr><td>broken", "<table><tr><th>Summary</th></tr></table>"])
def test_no_issue_table(html):
    with pytest.raises(ExtractionError, match="No Jira issue table"):
        extract(html)


def test_ambiguous_tables_require_choice():
    html = fixture(2) + fixture(2)
    assert len(find_issue_tables(html)) == 2
    with pytest.raises(ExtractionError, match="Multiple issue tables"):
        extract(html)
    assert extract(html, table_index=1).table.index == 1


def test_email_escapes_source_values():
    result = extract(fixture(1).replace("Summary 1", "&lt;script&gt;bad&lt;/script&gt;"))
    message = Message("id", "hello <script>", "today", "sender")
    body = build_test_email("box@example.com", message, "OBDTA", result)
    assert "&lt;script&gt;bad&lt;/script&gt;" in body
    assert "<script>" not in body
