from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Message:
    id: str
    subject: str
    received: str
    sender: str
    body_type: str = ""
    body_html: str = ""
    web_link: str = ""

    @classmethod
    def from_graph(cls, data: dict[str, Any]) -> "Message":
        body = data.get("body") or {}
        sender = ((data.get("from") or {}).get("emailAddress") or {}).get("address", "")
        return cls(
            str(data.get("id") or ""), str(data.get("subject") or ""),
            str(data.get("receivedDateTime") or ""), str(sender),
            str(body.get("contentType") or ""), str(body.get("content") or ""),
            str(data.get("webLink") or ""),
        )


@dataclass(frozen=True)
class IssueTable:
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    score: int
    index: int


@dataclass(frozen=True)
class Extraction:
    table: IssueTable
    selected: tuple[tuple[str, ...], ...]
