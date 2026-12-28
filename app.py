"""Local Streamlit UI for phase 1. Run: streamlit run app.py"""
import hashlib
import json
import os

import pandas as pd
import streamlit as st

from src.config import MAILBOX_DEFAULT, RECIPIENT_DEFAULT, ConfigurationError, Settings
from src.email_templates import build_test_email, test_subject
from src.graph_auth import AuthenticationError, acquire_token
from src.graph_mail import GraphError, GraphMail, SendUncertain
from src.jira_subscription_parser import ExtractionError, extract, find_issue_tables
from src.logging_utils import DuplicateSendError, SendHistory, row_digest


st.set_page_config(page_title="Orange Jira Subscription Manager", page_icon="🍊", layout="wide")
st.markdown("""<style>
  .block-container {max-width: 1250px; padding-top: 2rem}
  h1, h2, h3 {color: #18364c}
  div[data-testid="stMetric"] {background: #f5f8fa; padding: 12px; border-radius: 8px}
</style>""", unsafe_allow_html=True)


def event(status: str, message: str) -> None:
    # Only predefined, sanitized strings are passed here.
    st.session_state.setdefault("events", []).insert(0, {"status": status, "message": message})
    st.session_state["events"] = st.session_state["events"][:20]


def client(settings: Settings) -> GraphMail:
    return GraphMail(acquire_token(settings.tenant_id, settings.client_id, settings.client_secret))


def validate(settings: Settings) -> bool:
    try:
        settings.validate()
        return True
    except ConfigurationError as exc:
        st.error(str(exc))
        event("FAILED", str(exc))
        return False


st.title("🍊 Orange Jira Subscription Manager")
st.caption("Phase 1 · Jira subscription preview and controlled test email")

with st.sidebar:
    st.header("Configuration")
    st.subheader("Jira")
    project_key = st.text_input("Jira Project Key (pkey)", value=os.getenv("JIRA_PROJECT_KEY", ""))
    st.text_input("Jira Base URL (optional)", value=os.getenv("JIRA_BASE_URL", ""))
    st.text_input("Jira API Token (optional)", value=os.getenv("JIRA_API_TOKEN", ""), type="password")
    st.caption("Phase 1 does not call Jira APIs.")
    st.subheader("Microsoft Graph")
    tenant = st.text_input("Tenant ID", value=os.getenv("TENANT_ID", ""))
    app_id = st.text_input("Client ID", value=os.getenv("CLIENT_ID", ""))
    secret = st.text_input("Client Secret", value=os.getenv("CLIENT_SECRET", ""), type="password")
    mailbox = st.text_input("Shared Mailbox Email Address", value=os.getenv("SHARED_MAILBOX", MAILBOX_DEFAULT))
    folder_path = st.text_input("Mailbox Folder Path", value=os.getenv("MAILBOX_FOLDER_PATH", "ADT_SYNC/OrangeSouscription"))
    sender = st.text_input("Sender Mailbox Address", value=os.getenv("SENDER_MAILBOX", MAILBOX_DEFAULT))
    st.subheader("Test email & extraction")
    recipient = st.text_input("Test Recipient", value=os.getenv("TEST_RECIPIENT", RECIPIENT_DEFAULT))
    subject_filter = st.text_input("Subscription subject filter", value=os.getenv("SUBJECT_FILTER", "[JIRA-ITO] Subscription"))
    st.number_input("Maximum issue rows", value=4, min_value=4, max_value=4, disabled=True)

settings = Settings(tenant, app_id, secret, mailbox, folder_path, sender, recipient, project_key, subject_filter)
# Invalidate previews if any configuration changes. Only a digest is retained.
fingerprint = hashlib.sha256(json.dumps(settings.__dict__, sort_keys=True).encode()).hexdigest()
if st.session_state.get("fingerprint") != fingerprint:
    for key in ("messages", "extraction", "source_message", "candidates", "candidate_html", "selected_id", "connection"):
        st.session_state.pop(key, None)
    st.session_state["fingerprint"] = fingerprint

st.subheader("Connection")
st.info(f"Status: {st.session_state.get('connection', 'READY')}")
if st.button("Load subscription emails", type="primary") and validate(settings):
    try:
        with st.spinner("Connecting to Microsoft Graph and locating the folder..."):
            graph = client(settings)
            folder_id = graph.resolve_folder(mailbox, folder_path)
            messages = graph.list_messages(mailbox, folder_id, subject_filter, project_key)
        st.session_state["messages"] = messages
        st.session_state["connection"] = "CONNECTED"
        event("CONNECTED", f"Folder resolved; {len(messages)} matching subscription email(s) found.")
    except (AuthenticationError, GraphError) as exc:
        st.session_state["connection"] = "FAILED"
        st.error(str(exc))
        event("FAILED", str(exc))

st.subheader("Subscription Extraction")
messages = st.session_state.get("messages", [])
if messages:
    ids = [m.id for m in messages]
    selected_id = st.selectbox("Matching emails, newest first", ids, format_func=lambda value: next(
        f"{m.received} · {m.subject} · {m.sender}" for m in messages if m.id == value))
    if st.session_state.get("selected_id") != selected_id:
        for key in ("extraction", "source_message", "candidates", "candidate_html"):
            st.session_state.pop(key, None)
        st.session_state["selected_id"] = selected_id
else:
    selected_id = None
    st.caption("Load subscriptions to select a message. The newest match is selected by default.")

candidates = st.session_state.get("candidates", [])
chosen_table = None
if len(candidates) > 1:
    st.warning("Several issue tables were detected. Check their headers and row counts, then select one.")
    options = [c.index for c in candidates]
    chosen_table = st.selectbox("Issue table", options, format_func=lambda i: next(
        f"Table {i + 1} · {', '.join(c.headers)} · {len(c.rows)} rows" for c in candidates if c.index == i))

if st.button("Extract Subscription", disabled=not bool(selected_id)) and validate(settings):
    st.session_state["connection"] = "EXTRACTING"
    try:
        if chosen_table is not None and st.session_state.get("candidate_html"):
            message = st.session_state["source_message"]
            html = st.session_state["candidate_html"]
            result = extract(html, table_index=chosen_table)
        else:
            with st.spinner("Reading and parsing the selected subscription..."):
                graph = client(settings)
                # Re-resolve and verify folder membership on each extraction.
                folder_id = graph.resolve_folder(mailbox, folder_path)
                current = graph.list_messages(mailbox, folder_id, subject_filter, project_key)
                if selected_id not in {m.id for m in current}:
                    raise GraphError("The selected message is no longer in the matching folder results.")
                message = graph.get_message(mailbox, selected_id)
                if message.id != selected_id or message.body_type.casefold() != "html":
                    raise ExtractionError("The selected message did not return an HTML body.")
                html = message.body_html
                candidates = find_issue_tables(html)
                if not candidates:
                    raise ExtractionError("No Jira issue table with recognizable headers and issue rows was found.")
                if len(candidates) > 1 and candidates[0].score == candidates[1].score:
                    st.session_state["candidates"] = candidates
                    st.session_state["candidate_html"] = html
                    st.session_state["source_message"] = message
                    st.session_state["connection"] = "CONNECTED"
                    st.warning("Multiple equally likely tables found. Select a table and click Extract Subscription again.")
                    st.stop()
                result = extract(html)
        st.session_state["extraction"] = result
        st.session_state["source_message"] = message
        st.session_state["connection"] = "EXTRACTED"
        st.session_state.pop("candidate_html", None)
        event("EXTRACTED", f"Extracted {len(result.selected)} of {len(result.table.rows)} detected issue rows.")
    except (AuthenticationError, GraphError, ExtractionError) as exc:
        st.session_state["connection"] = "FAILED"
        st.error(str(exc))
        event("FAILED", str(exc))

result = st.session_state.get("extraction")
message = st.session_state.get("source_message")
if result and message:
    st.subheader("Results Preview")
    a, b, c = st.columns(3)
    a.metric("Detected issue rows", len(result.table.rows))
    b.metric("Selected issue rows", len(result.selected))
    c.metric("Extraction status", "EXTRACTED")
    st.write(f"**Shared mailbox:** {mailbox}  \n**Folder:** {folder_path}  \n**Subscription subject:** {message.subject}  \n**Received:** {message.received}  \n**Jira Project Key:** {project_key}")
    st.dataframe(pd.DataFrame(result.selected, columns=result.table.headers), hide_index=True, use_container_width=True)
    with st.expander("Extraction diagnostics"):
        st.write(f"Selected HTML table: {result.table.index + 1}; candidate tables: {len(candidates) or 1}; headers: {', '.join(result.table.headers)}")

    st.subheader("Email Delivery")
    body = build_test_email(mailbox, message, project_key, result)
    subject = test_subject(project_key)
    st.write(f"**To:** {recipient}  \n**From:** {sender}  \n**Subject:** {subject}")
    st.html(body)
    digest = row_digest(result.table.headers, result.selected)
    history = SendHistory()
    duplicate = history.exists(message.id, sender, recipient, digest)
    if duplicate:
        st.warning("A send attempt for these rows is already recorded. Automatic repeat sending is blocked.")
    if st.button("Send Test Email", disabled=duplicate):
        if validate(settings):
            try:
                attempt = history.begin(message.id, sender, recipient, digest)
                try:
                    client(settings).send_mail(sender, recipient, subject, body)
                except SendUncertain as exc:
                    history.finish(attempt, "SEND_UNCERTAIN")
                    st.session_state["connection"] = "SEND_UNCERTAIN"
                    st.error(str(exc))
                    event("SEND_UNCERTAIN", "Send outcome unknown; no automatic resend.")
                except (AuthenticationError, GraphError) as exc:
                    history.finish(attempt, "FAILED")
                    st.session_state["connection"] = "FAILED"
                    st.error(str(exc))
                    event("FAILED", "Graph did not accept the send request.")
                else:
                    history.finish(attempt, "SEND_ACCEPTED")
                    st.session_state["connection"] = "SEND_ACCEPTED"
                    st.success("Microsoft Graph returned 202 Accepted. Final delivery is not verified.")
                    event("SEND_ACCEPTED", "Graph accepted the test email request (HTTP 202).")
            except DuplicateSendError as exc:
                st.warning(str(exc))
else:
    st.subheader("Email Delivery")
    st.button("Send Test Email", disabled=True)

st.subheader("Execution Log")
for item in st.session_state.get("events", []):
    st.write(f"**{item['status']}** · {item['message']}")
