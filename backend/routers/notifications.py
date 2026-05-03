"""
routers/notifications.py
──────────────────────────────────────────────────────────────────────────────
GET  /notifications         — list notifications for current user
GET  /notifications/unread  — unread count only (for polling)
POST /notifications/{id}/read     — mark one as read
POST /notifications/read-all      — mark all as read
"""

from fastapi import APIRouter, Depends
import database as db
from auth import oauth2_scheme, get_current_user

router = APIRouter()


def _current(token: str = Depends(oauth2_scheme)) -> dict:
    return get_current_user(token)


@router.get("")
async def list_notifications(user: dict = Depends(_current)):
    notifs = db.get_notifications(user["email"])
    return {"notifications": notifs, "unread": sum(1 for n in notifs if not n["read"])}


@router.get("/unread")
async def unread_count(user: dict = Depends(_current)):
    return {"unread": db.count_unread(user["email"])}


@router.post("/{notif_id}/read")
async def mark_read(notif_id: str, user: dict = Depends(_current)):
    db.mark_notification_read(notif_id, user["email"])
    return {"ok": True}


@router.post("/read-all")
async def mark_all_read(user: dict = Depends(_current)):
    db.mark_all_read(user["email"])
    return {"ok": True}
