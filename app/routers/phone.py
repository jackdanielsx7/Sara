"""Phone Bridge API routes (SMS & Notifications) with constant-time token protection."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request

from app.models import PhoneSendRequest, PhoneWebhookMessage
from app.services.phone_bridge import (
    ensure_phone_token,
    get_lan_ip,
    push_to_ntfy_if_configured,
    record_phone_event,
    rotate_phone_token,
    verify_phone_token,
)

router = APIRouter(prefix="/api/phone", tags=["phone-bridge"])


@router.get("/status")
def phone_status(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    token = ensure_phone_token(db)
    s = db.get_settings_map()
    lan_ip = get_lan_ip()
    with db.connect() as conn:
        total_msgs = conn.execute("SELECT COUNT(*) FROM phone_messages").fetchone()[0]
        unread = conn.execute("SELECT COUNT(*) FROM phone_messages WHERE direction = 'inbound' AND status = 'received'").fetchone()[0]
    return {
        "paired": True,
        "lan_ip": lan_ip,
        "webhook_url": f"http://{lan_ip}:8000/api/phone/webhook",
        "outbound_url": f"http://{lan_ip}:8000/api/phone/outbound",
        "pairing_token": token,
        "ntfy_url": s.get("phone_ntfy_url", ""),
        "total_messages": total_msgs,
        "unread_count": unread,
    }


@router.post("/token/rotate")
def rotate_token(request: Request) -> dict[str, str]:
    new_token = rotate_phone_token(request.app.state.db)
    return {"pairing_token": new_token}


@router.post("/ntfy")
def save_ntfy_url(payload: dict[str, str], request: Request) -> dict[str, str]:
    url = (payload.get("ntfy_url") or "").strip()
    if url and not url.startswith(("https://", "http://")):
        raise HTTPException(status_code=400, detail="ntfy URL must start with http:// or https://")
    request.app.state.db.set_setting("phone_ntfy_url", url)
    return {"ntfy_url": url}


@router.post("/webhook", status_code=201)
def phone_inbound_webhook(
    payload: PhoneWebhookMessage,
    request: Request,
    x_sara_phone_token: str | None = Header(default=None),
) -> dict[str, Any]:
    db = request.app.state.db
    if not verify_phone_token(db, x_sara_phone_token):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Sara-Phone-Token")
    return record_phone_event(
        db=db,
        direction="inbound",
        channel=payload.channel,
        body=payload.body,
        sender=payload.sender,
        phone_number=payload.phone_number,
        app_name=payload.app_name,
        title=payload.title,
        status="received",
    )


@router.get("/messages")
def list_phone_messages(request: Request, channel: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
    db = request.app.state.db
    sql = "SELECT * FROM phone_messages"
    params: list[Any] = []
    if channel in ("sms", "notification"):
        sql += " WHERE channel = ?"
        params.append(channel)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


@router.post("/send", status_code=201)
def queue_phone_outbound(payload: PhoneSendRequest, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    ntfy_sent = False
    if payload.channel == "notification":
        ntfy_sent = push_to_ntfy_if_configured(db, payload.title, payload.body, payload.ntfy_topic_url)
    item = record_phone_event(
        db=db,
        direction="outbound",
        channel=payload.channel,
        body=payload.body,
        phone_number=payload.phone_number,
        title=payload.title,
        status="sent" if ntfy_sent else "queued",
    )
    item["ntfy_pushed"] = ntfy_sent
    return item


@router.get("/outbound")
def poll_phone_outbound(
    request: Request,
    x_sara_phone_token: str | None = Header(default=None),
) -> list[dict[str, Any]]:
    """Polled securely by the user's phone (Tasker/MacroDroid) to deliver queued SMS or notifications."""
    db = request.app.state.db
    if not verify_phone_token(db, x_sara_phone_token):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Sara-Phone-Token")
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM phone_messages WHERE direction = 'outbound' AND status = 'queued' ORDER BY id ASC LIMIT 20"
        ).fetchall()
        ids = [r["id"] for r in rows]
        if ids:
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"UPDATE phone_messages SET status = 'sent' WHERE id IN ({placeholders})", ids)
    return [dict(r) for r in rows]
