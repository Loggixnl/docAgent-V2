"""Relay a widget chat to a human agent in the IndepHR help desk.

The widget keeps its own window; this module talks to IndepHR's public widget
API as a normal visitor so agent replies can be polled back.
"""
import requests
import config


class IndepHRBridgeError(Exception):
    """Raised when the IndepHR widget API rejects or fails a bridge call."""


def _headers(session_token=None):
    headers = {
        "X-IndepHR-Inbox-ID": config.INDEPHR_INBOX_ID,
        "Content-Type": "application/json",
    }
    if session_token:
        headers["Authorization"] = f"Bearer {session_token}"
    return headers


def _request(method, path, session_token=None, payload=None, timeout=15):
    """Call the IndepHR widget API and return the envelope's data."""
    if not config.INDEPHR_ENABLED:
        raise IndepHRBridgeError("Human handoff is not configured on this server.")
    url = f"{config.INDEPHR_BASE_URL}{path}"
    try:
        response = requests.request(method, url, headers=_headers(session_token), json=payload, timeout=timeout)
    except requests.RequestException as exc:
        raise IndepHRBridgeError(f"Could not reach the help desk: {exc}")

    if response.status_code >= 400:
        detail = ""
        try:
            body = response.json()
            detail = body.get("message") or body.get("detail") or ""
        except ValueError:
            pass
        raise IndepHRBridgeError(detail or f"Help desk returned HTTP {response.status_code}.")

    try:
        body = response.json()
    except ValueError:
        raise IndepHRBridgeError("Help desk returned an invalid response.")
    return body.get("data", body)


def start_conversation(message, lang="en"):
    """Create a visitor conversation in IndepHR. Returns (conversation_uuid, session_token)."""
    data = _request(
        "POST",
        "/api/v1/widget/chat/conversations/init",
        payload={"message": message, "lang": lang, "form_data": {}},
    )
    conversation_uuid = (data.get("conversation") or {}).get("uuid")
    session_token = data.get("session_token")
    if not conversation_uuid or not session_token:
        raise IndepHRBridgeError("Help desk did not return a conversation.")
    # Mark the conversation as human so IndepHR's own AI relay stays quiet
    # and the handoff team assignment / connected message happen here.
    _request(
        "POST",
        f"/api/v1/widget/chat/conversations/{conversation_uuid}/request-human",
        session_token=session_token,
        payload={"lang": lang},
    )
    return conversation_uuid, session_token


def send_message(conversation_uuid, session_token, message):
    """Post a visitor message into the IndepHR conversation."""
    _request(
        "POST",
        f"/api/v1/widget/chat/conversations/{conversation_uuid}/message",
        session_token=session_token,
        payload={"message": message},
    )


def fetch_agent_messages(conversation_uuid, session_token):
    """Return human/agent messages from the IndepHR conversation, oldest first."""
    data = _request(
        "GET",
        f"/api/v1/widget/chat/conversations/{conversation_uuid}",
        session_token=session_token,
    )
    agent_messages = []
    for message in data.get("messages") or []:
        author = message.get("author") or {}
        # Customer-side authors are "visitor"/"contact"; only relay the agent side.
        if author.get("type") not in ("agent", "ai_assistant"):
            continue
        agent_messages.append({
            "uuid": message.get("uuid") or str(message.get("id")),
            "content": message.get("text_content") or message.get("content") or "",
            "author": author.get("first_name") or "Agent",
            "created_at": message.get("created_at") or "",
        })
    return agent_messages
