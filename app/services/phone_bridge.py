"""Secure Phone Bridge for SMS text messages and mobile notifications."""

from __future__ import annotations

import hmac
import secrets
import socket
from typing import Any

import httpx

from app.db import Database, utc_now


def get_lan_ip() -> str:
    """Best-effort local Wi-Fi IP so the user's phone can reach SARA AGENT."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def ensure_phone_token(db: Database) -> str:
    """Return existing phone pairing token or generate a fresh cryptographic token."""
    s = db.get_settings_map()
    token = (s.get("phone_api_token") or "").strip()
    if not token:
        token = secrets.token_urlsafe(24)
        db.set_setting("phone_api_token", token)
    return token


def rotate_phone_token(db: Database) -> str:
    """Generate a new pairing token, invalidating old phone connections."""
    token = secrets.token_urlsafe(24)
    db.set_setting("phone_api_token", token)
    db.log_activity("phone.token_rotated", "Rotated phone pairing security token")
    return token


def verify_phone_token(db: Database, provided_token: str | None) -> bool:
    """Constant-time verification of X-Sara-Phone-Token header."""
    if not provided_token:
        return False
    expected = ensure_phone_token(db)
    return hmac.compare_digest(expected.encode("utf-8"), provided_token.strip().encode("utf-8"))


def record_phone_event(
    db: Database,
    direction: str,
    channel: str,
    body: str,
    sender: str = "",
    phone_number: str = "",
    app_name: str = "",
    title: str = "",
    status: str = "received",
) -> dict[str, Any]:
    now = utc_now()
    with db.connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO phone_messages (direction, channel, sender, phone_number, app_name, title, body, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (direction, channel, sender.strip(), phone_number.strip(), app_name.strip(), title.strip(), body.strip(), status, now),
        )
        row = conn.execute("SELECT * FROM phone_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
    db.log_activity(f"phone.{channel}.{direction}", f"{channel.upper()} {direction}: {title or sender or phone_number}")
    return dict(row)


def push_to_ntfy_if_configured(db: Database, title: str, body: str, topic_url: str | None = None) -> bool:
    """Optionally push an instant notification to an ntfy.sh / self-hosted ntfy topic."""
    url = (topic_url or db.get_settings_map().get("phone_ntfy_url") or "").strip()
    if not url or not url.startswith(("https://", "http://")):
        return False
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.post(url, content=body.encode("utf-8"), headers={"Title": title[:100]})
            return resp.status_code < 400
    except Exception:
        return False
