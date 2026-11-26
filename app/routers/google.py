"""Google Workspace (Gmail & Calendar) and Reminders API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from app.models import EmailSendRequest, ReminderCreate, ReminderUpdate
from app.services.google_workspace import (
    connect_google_oauth,
    get_google_status,
    list_recent_emails,
    save_client_credentials,
    send_gmail,
)
from app.services.reminders import create_reminder_record, parse_remind_at

router = APIRouter(prefix="/api", tags=["google-and-reminders"])


@router.get("/google/status")
def google_status() -> dict[str, Any]:
    return get_google_status()


@router.post("/google/credentials")
async def upload_google_credentials(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = (await file.read()).decode("utf-8", errors="ignore")
    if '"installed"' not in raw and '"web"' not in raw:
        raise HTTPException(status_code=400, detail="Invalid Google OAuth credentials.json")
    save_client_credentials(raw)
    return get_google_status()


@router.post("/google/connect")
def google_connect() -> dict[str, Any]:
    try:
        return connect_google_oauth()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Google OAuth failed: {exc}") from exc


@router.get("/google/emails")
def google_emails(limit: int = 8) -> dict[str, Any]:
    status = get_google_status()
    if not status["connected"]:
        return {"connected": False, "emails": []}
    return {"connected": True, "emails": list_recent_emails(limit=limit)}


@router.post("/google/emails/send")
def google_send_email(payload: EmailSendRequest) -> dict[str, Any]:
    try:
        return send_gmail(payload.to, payload.subject, payload.body)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/reminders")
def list_reminders(request: Request, status: str | None = None) -> list[dict[str, Any]]:
    db = request.app.state.db
    sql = "SELECT * FROM reminders"
    params: list[Any] = []
    if status:
        sql += " WHERE status = ?"
        params.append(status)
    sql += " ORDER BY CASE status WHEN 'pending' THEN 1 ELSE 2 END, remind_at ASC LIMIT 50"
    with db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "remind_at": r["remind_at"],
            "task_id": r["task_id"],
            "google_event_id": r["google_event_id"],
            "email_notify": bool(r["email_notify"]),
            "status": r["status"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


@router.post("/reminders", status_code=201)
def create_reminder(payload: ReminderCreate, request: Request) -> dict[str, Any]:
    remind_at = parse_remind_at(payload.title, explicit_iso=payload.remind_at)
    return create_reminder_record(
        db=request.app.state.db,
        title=payload.title,
        remind_at=remind_at,
        task_id=payload.task_id,
        email_notify=payload.email_notify,
    )


@router.patch("/reminders/{reminder_id}")
def update_reminder(reminder_id: int, payload: ReminderUpdate, request: Request) -> dict[str, Any]:
    db = request.app.state.db
    updates = payload.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided")
    assignments = ", ".join(f"{k} = ?" for k in updates)
    with db.connect() as conn:
        cur = conn.execute(f"UPDATE reminders SET {assignments} WHERE id = ?", list(updates.values()) + [reminder_id])
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Reminder not found")
        r = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
    return {
        "id": r["id"],
        "title": r["title"],
        "remind_at": r["remind_at"],
        "task_id": r["task_id"],
        "google_event_id": r["google_event_id"],
        "email_notify": bool(r["email_notify"]),
        "status": r["status"],
    }


@router.delete("/reminders/{reminder_id}")
def delete_reminder(reminder_id: int, request: Request) -> dict[str, Any]:
    with request.app.state.db.connect() as conn:
        cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Reminder not found")
    return {"deleted": True, "id": reminder_id}
