"""Small, scoped Microsoft Graph mail client."""
import re
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlparse

import requests

from .models import Message

BASE = "https://graph.microsoft.com/v1.0"
MESSAGE_FIELDS = "id,subject,receivedDateTime,from,body,webLink"


class GraphError(RuntimeError):
    pass


class SendUncertain(GraphError):
    pass


def _id(value: str) -> str:
    return quote(value, safe="")


class GraphMail:
    def __init__(self, token: str, session=None, timeout: int = 15, sleeper=time.sleep):
        self.session = session or requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})
        self.timeout = timeout
        self.sleeper = sleeper

    def _safe_url(self, url: str) -> str:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "graph.microsoft.com" or not parsed.path.startswith("/v1.0/"):
            raise GraphError("Graph returned an invalid pagination link.")
        return url

    def _request(self, method: str, url: str, **kwargs):
        self._safe_url(url)
        for attempt in range(3 if method == "GET" else 1):
            try:
                response = self.session.request(method, url, timeout=self.timeout, **kwargs)
            except requests.Timeout:
                if method == "POST":
                    raise SendUncertain("The send request timed out. It may have been accepted; do not resend automatically.") from None
                raise GraphError("Microsoft Graph timed out while reading mail.") from None
            except requests.RequestException:
                if method == "POST":
                    raise SendUncertain("The send request had a network error. Its outcome is unknown; do not resend automatically.") from None
                raise GraphError("Could not reach Microsoft Graph.") from None
            if response.status_code in (429, 500, 502, 503, 504) and method == "GET" and attempt < 2:
                retry = response.headers.get("Retry-After", "")
                try:
                    seconds = float(retry)
                except ValueError:
                    try:
                        seconds = max(0, (parsedate_to_datetime(retry) - datetime.now(parsedate_to_datetime(retry).tzinfo)).total_seconds())
                    except (TypeError, ValueError, OverflowError):
                        seconds = 2 ** attempt
                self.sleeper(max(seconds, 0))
                continue
            if response.status_code in (401, 403, 404, 429) or response.status_code >= 500:
                labels = {401: "Authentication was rejected", 403: "Mailbox permission was denied", 404: "Mailbox or resource was not found", 429: "Rate limit reached"}
                raise GraphError(f"Microsoft Graph: {labels.get(response.status_code, 'Service error')} (HTTP {response.status_code}).")
            if not 200 <= response.status_code < 300:
                raise GraphError(f"Microsoft Graph request failed (HTTP {response.status_code}).")
            return response
        raise GraphError("Microsoft Graph request failed after retries.")

    def _pages(self, url: str, params=None):
        seen = set()
        collection_path = urlparse(url).path
        for _ in range(100):
            if url in seen:
                raise GraphError("Graph pagination repeated a link.")
            seen.add(url)
            response = self._request("GET", url, params=params)
            params = None
            try:
                data = response.json()
                values = data["value"]
                if not isinstance(values, list):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                raise GraphError("Microsoft Graph returned an invalid list response.") from None
            yield from values
            url = data.get("@odata.nextLink")
            if not url:
                return
            self._safe_url(url)
            if urlparse(url).path != collection_path:
                raise GraphError("Graph pagination changed the requested collection.")
        raise GraphError("Graph pagination exceeded the safety limit.")

    def resolve_folder(self, mailbox: str, folder_path: str) -> str:
        root = f"{BASE}/users/{_id(mailbox)}/mailFolders"
        parent = None
        for name in (p.strip() for p in folder_path.split("/")):
            url = root if parent is None else f"{root}/{_id(parent)}/childFolders"
            found = next((f for f in self._pages(url, {"$select": "id,displayName", "$top": 100})
                          if str(f.get("displayName", "")).casefold() == name.casefold()), None)
            if not found or not found.get("id"):
                stage = "mailbox root" if parent is None else f"parent folder {previous}"
                raise GraphError(f"Folder '{name}' was not found under {stage}.")
            parent, previous = str(found["id"]), name
        return parent

    def list_messages(self, mailbox: str, folder_id: str, subject_filter: str, project_key: str) -> list[Message]:
        url = f"{BASE}/users/{_id(mailbox)}/mailFolders/{_id(folder_id)}/messages"
        params = {"$select": "id,subject,receivedDateTime,from,webLink", "$top": 100, "$orderby": "receivedDateTime desc"}
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(project_key)}(?![A-Za-z0-9_])", re.I)
        result = []
        for raw in self._pages(url, params):
            message = Message.from_graph(raw)
            if subject_filter.casefold() in message.subject.casefold() and pattern.search(message.subject):
                result.append(message)
        return sorted(result, key=lambda m: m.received, reverse=True)

    def get_message(self, mailbox: str, message_id: str) -> Message:
        url = f"{BASE}/users/{_id(mailbox)}/messages/{_id(message_id)}"
        response = self._request("GET", url, params={"$select": MESSAGE_FIELDS}, headers={"Prefer": 'outlook.body-content-type="html"'})
        try:
            return Message.from_graph(response.json())
        except (ValueError, TypeError, AttributeError):
            raise GraphError("Microsoft Graph returned an invalid message.") from None

    def send_mail(self, sender: str, recipient: str, subject: str, html_body: str) -> None:
        url = f"{BASE}/users/{_id(sender)}/sendMail"
        payload = {"message": {"subject": subject, "body": {"contentType": "HTML", "content": html_body},
                               "toRecipients": [{"emailAddress": {"address": recipient}}]}, "saveToSentItems": True}
        response = self._request("POST", url, json=payload)
        if response.status_code != 202:
            raise GraphError(f"Graph send did not return 202 Accepted (HTTP {response.status_code}).")
