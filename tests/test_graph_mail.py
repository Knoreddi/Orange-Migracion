import json

import pytest
import requests

from src.graph_auth import AuthenticationError, acquire_token
from src.graph_mail import GraphError, GraphMail, SendUncertain
from src.config import ConfigurationError, Settings
from src.logging_utils import DuplicateSendError, SendHistory


class Response:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code = status
        self.data = data or {}
        self.headers = headers or {}

    def json(self):
        return self.data


class Session:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.headers = {}
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        value = next(self.responses)
        if isinstance(value, Exception):
            raise value
        return value


def test_auth_success_and_sanitized_failure(monkeypatch):
    class App:
        def __init__(self, **kwargs):
            assert kwargs["client_credential"] == "secret"

        def acquire_token_for_client(self, scopes):
            assert scopes == ["https://graph.microsoft.com/.default"]
            return {"access_token": "token"}

    monkeypatch.setattr("src.graph_auth.msal.ConfidentialClientApplication", App)
    assert acquire_token("tenant", "client", "secret") == "token"

    class Bad(App):
        def acquire_token_for_client(self, scopes):
            return {"error_description": "secret detail"}

    monkeypatch.setattr("src.graph_auth.msal.ConfidentialClientApplication", Bad)
    with pytest.raises(AuthenticationError) as error:
        acquire_token("tenant", "client", "secret")
    assert "secret detail" not in str(error.value)


def test_folder_navigation_and_pagination():
    session = Session([
        Response(data={"value": [{"id": "other", "displayName": "Other"}], "@odata.nextLink": "https://graph.microsoft.com/v1.0/users/shared%40example.com/mailFolders?$skiptoken=x"}),
        Response(data={"value": [{"id": "parent", "displayName": "ADT_SYNC"}]}),
        Response(data={"value": [{"id": "child", "displayName": "OrangeSouscription"}]}),
    ])
    graph = GraphMail("token", session=session)
    assert graph.resolve_folder("shared@example.com", "ADT_SYNC/OrangeSouscription") == "child"
    assert "/childFolders" in session.calls[2][1]


def test_pagination_cannot_switch_mailbox():
    session = Session([Response(data={"value": [], "@odata.nextLink": "https://graph.microsoft.com/v1.0/users/other/mailFolders"})])
    graph = GraphMail("token", session=session)
    with pytest.raises(GraphError, match="changed the requested collection"):
        list(graph._pages("https://graph.microsoft.com/v1.0/users/selected/mailFolders"))


def test_missing_folder():
    graph = GraphMail("token", session=Session([Response(data={"value": []})]))
    with pytest.raises(GraphError, match="ADT_SYNC.*mailbox root"):
        graph.resolve_folder("shared@example.com", "ADT_SYNC/OrangeSouscription")


def test_subject_filter_and_newest_first():
    def msg(id, subject, date):
        return {"id": id, "subject": subject, "receivedDateTime": date}

    session = Session([Response(data={"value": [
        msg("old", "[JIRA-ITO] Subscription: OBDTA issues", "2024-01-01"),
        msg("wrong", "[JIRA-ITO] Subscription: OTHER issues", "2024-01-03"),
        msg("new", "[jira-ito] subscription: obdta items", "2024-01-02"),
    ]})])
    result = GraphMail("token", session=session).list_messages("box@example.com", "folder", "[JIRA-ITO] Subscription", "OBDTA")
    assert [m.id for m in result] == ["new", "old"]


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_http_errors(status):
    session = Session([Response(status)] * 3)
    graph = GraphMail("token", session=session, sleeper=lambda _: None)
    with pytest.raises(GraphError, match=f"HTTP {status}"):
        list(graph._pages("https://graph.microsoft.com/v1.0/users/x/mailFolders"))
    assert len(session.calls) == (3 if status in (429, 500) else 1)


def test_retry_after_and_no_post_retry():
    sleeps = []
    session = Session([Response(429, headers={"Retry-After": "3"}), Response(data={"value": []})])
    list(GraphMail("token", session=session, sleeper=sleeps.append)._pages("https://graph.microsoft.com/v1.0/users/x/mailFolders"))
    assert sleeps == [3]
    session = Session([Response(503)])
    with pytest.raises(GraphError, match="503"):
        GraphMail("token", session=session).send_mail("a@example.com", "b@example.com", "subject", "<p>x</p>")
    assert len(session.calls) == 1


def test_send_timeout_uncertain_and_duplicate_prevention(tmp_path):
    history = SendHistory(tmp_path)
    path = history.begin("msg", "from@example.com", "to@example.com", "digest")
    session = Session([requests.Timeout()])
    with pytest.raises(SendUncertain):
        GraphMail("token", session=session).send_mail("from@example.com", "to@example.com", "test", "<p>test</p>")
    history.finish(path, "SEND_UNCERTAIN")
    assert json.loads(path.read_text())["status"] == "SEND_UNCERTAIN"
    with pytest.raises(DuplicateSendError):
        history.begin("msg", "from@example.com", "to@example.com", "digest")


def test_send_202_payload():
    session = Session([Response(202)])
    GraphMail("token", session=session).send_mail("sender@example.com", "to@example.com", "subject", "<p>x</p>")
    method, url, kw = session.calls[0]
    assert method == "POST" and url.endswith("/users/sender%40example.com/sendMail")
    assert kw["json"]["message"]["toRecipients"][0]["emailAddress"]["address"] == "to@example.com"
    assert kw["json"]["saveToSentItems"] is True


def test_phase_one_recipient_and_ids_are_validated():
    base = dict(tenant_id="00000000-0000-0000-0000-000000000001", client_id="00000000-0000-0000-0000-000000000002",
                client_secret="secret", shared_mailbox="box@example.com", folder_path="ADT_SYNC/OrangeSouscription",
                sender_mailbox="box@example.com", recipient="knoreddi@emeal.nttdata.com", project_key="OBDTA",
                subject_filter="[JIRA-ITO] Subscription")
    assert Settings(**base).validate()
    with pytest.raises(ConfigurationError, match="only"):
        Settings(**(base | {"recipient": "other@example.com"})).validate()
    with pytest.raises(ConfigurationError, match="UUID"):
        Settings(**(base | {"tenant_id": "../../elsewhere"})).validate()
