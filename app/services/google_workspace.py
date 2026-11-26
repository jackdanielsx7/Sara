"""Google Workspace (Gmail + Calendar Reminders) integration for SARA AGENT."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

from app.config import BASE_DIR

DATA_DIR = BASE_DIR / "data"
GOOGLE_CREDS_PATH = DATA_DIR / "google_credentials.json"
GOOGLE_TOKEN_PATH = DATA_DIR / "google_token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
]


def _load_credentials() -> Any | None:
    if not GOOGLE_TOKEN_PATH.exists():
        return None
    try:
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(str(GOOGLE_TOKEN_PATH), SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(GoogleRequest())
            GOOGLE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        return creds if creds and creds.valid else None
    except Exception:
        return None


def get_google_status() -> dict[str, Any]:
    """Return Google OAuth configuration and active account status."""
    has_creds = GOOGLE_CREDS_PATH.exists()
    creds = _load_credentials()
    email_address = ""
    if creds is not None:
        try:
            from googleapiclient.discovery import build

            service = build("gmail", "v1", credentials=creds, cache_discovery=False)
            profile = service.users().getProfile(userId="me").execute()
            email_address = profile.get("emailAddress", "")
        except Exception:
            pass
    return {
        "credentials_present": has_creds,
        "connected": creds is not None,
        "email": email_address,
        "credentials_path": str(GOOGLE_CREDS_PATH),
    }


def save_client_credentials(raw_json: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    GOOGLE_CREDS_PATH.write_text(raw_json, encoding="utf-8")


def connect_google_oauth() -> dict[str, Any]:
    """Run local OAuth flow using data/google_credentials.json."""
    if not GOOGLE_CREDS_PATH.exists():
        raise FileNotFoundError(
            f"Missing {GOOGLE_CREDS_PATH}. Upload your Google OAuth Desktop credentials.json first."
        )
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(GOOGLE_CREDS_PATH), SCOPES)
    creds = flow.run_local_server(port=0)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    GOOGLE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return get_google_status()


def list_recent_emails(limit: int = 8) -> list[dict[str, str]]:
    """Fetch recent Gmail messages if connected."""
    creds = _load_credentials()
    if creds is None:
        return []
    from googleapiclient.discovery import build

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    res = service.users().messages().list(userId="me", maxResults=limit).execute()
    messages = res.get("messages", [])
    results: list[dict[str, str]] = []
    for item in messages:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=item["id"], format="metadata", metadataHeaders=["From", "Subject", "Date"])
            .execute()
        )
        headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
        results.append(
            {
                "id": item["id"],
                "from": headers.get("From", ""),
                "subject": headers.get("Subject", "(No Subject)"),
                "date": headers.get("Date", ""),
                "snippet": msg.get("snippet", ""),
            }
        )
    return results


def send_gmail(to: str, subject: str, body: str) -> dict[str, Any]:
    """Send an email via connected Gmail account."""
    creds = _load_credentials()
    if creds is None:
        raise RuntimeError("Google account is not connected.")
    from googleapiclient.discovery import build

    mime = MIMEText(body)
    mime["to"] = to
    mime["subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode("utf-8")
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    sent = service.users().messages().send(userId="me", body={"raw": raw}).execute()
    return {"id": sent.get("id", ""), "to": to, "subject": subject}


def create_google_calendar_reminder(title: str, remind_at_iso: str, description: str = "") -> str:
    """Create a Google Calendar event with popup & email reminder; returns event ID or ''."""
    creds = _load_credentials()
    if creds is None:
        return ""
    try:
        from googleapiclient.discovery import build

        dt = datetime.fromisoformat(remind_at_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
        end_dt = dt + timedelta(minutes=30)

        event = {
            "summary": f"Reminder: {title}",
            "description": description or "Created by SARA AGENT",
            "start": {"dateTime": dt.isoformat()},
            "end": {"dateTime": end_dt.isoformat()},
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": 0},
                    {"method": "email", "minutes": 5},
                ],
            },
        }
        service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        created = service.events().insert(calendarId="primary", body=event).execute()
        return str(created.get("id", ""))
    except Exception:
        return ""
