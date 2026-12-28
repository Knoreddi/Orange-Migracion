"""Escaped HTML for the explicit phase 1 test message."""
from html import escape

from .models import Extraction, Message


def test_subject(project_key: str) -> str:
    return f"[Orange Subscription Test] {project_key} - First 4 Issues"


def build_test_email(mailbox: str, message: Message, project_key: str, extraction: Extraction) -> str:
    e = lambda value: escape(str(value), quote=True)
    headers = "".join(f"<th style='text-align:left;padding:9px;background:#ebf2f7;border-bottom:1px solid #c5d3dd'>{e(h)}</th>" for h in extraction.table.headers)
    rows = "".join("<tr>" + "".join(f"<td style='padding:9px;border-bottom:1px solid #dbe4ea'>{e(cell)}</td>" for cell in row) + "</tr>" for row in extraction.selected)
    return ("<html><body style='font-family:Arial,sans-serif;color:#193047'>"
            "<div style='max-width:900px;margin:auto'>"
            "<h2 style='color:#c45616'>Orange Jira Subscription Manager</h2>"
            "<p>Phase 1 test: selected issue rows from a Jira subscription.</p>"
            f"<p><b>Source mailbox:</b> {e(mailbox)}<br>"
            f"<b>Original subject:</b> {e(message.subject)}<br>"
            f"<b>Project key:</b> {e(project_key)}<br>"
            f"<b>Received:</b> {e(message.received)}<br>"
            f"<b>Extracted issues:</b> {len(extraction.selected)}</p>"
            f"<div style='overflow-x:auto'><table style='border-collapse:collapse;width:100%'><thead><tr>{headers}</tr></thead><tbody>{rows}</tbody></table></div>"
            "</div></body></html>")
