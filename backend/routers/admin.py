"""
routers/admin.py
──────────────────────────────────────────────────────────────────────────────
Admin-only endpoints. Every route requires role == 'admin'.

GET    /admin/stats                    — system-wide KPIs
GET    /admin/users                    — all users
POST   /admin/users                    — create a new approved user
PATCH  /admin/users/{email}/role       — change a user's role
DELETE /admin/users/{email}            — delete a user
GET    /admin/users/pending            — users awaiting approval
POST   /admin/users/{email}/approve    — approve a pending user
POST   /admin/users/{email}/reject     — reject (delete) a pending user
GET    /admin/documents                — all documents across users
DELETE /admin/documents/{id}           — delete any document
GET    /admin/activity                 — recent activity log
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import database as db
from auth import oauth2_scheme, get_current_user, pwd_context
import keycloak_admin

router = APIRouter()

VALID_ROLES = {"banking", "insurance", "compliance", "admin"}


def _require_admin(token: str = Depends(oauth2_scheme)) -> dict:
    user = get_current_user(token)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def admin_stats(_admin: dict = Depends(_require_admin)):
    stats = db.get_stats(is_admin=True)
    db_users = db.list_users()
    stats["total_users"] = len(db_users)
    stats["pending_users"] = sum(1 for u in db_users if u.get("status") == "pending")
    return stats


# ── Users ─────────────────────────────────────────────────────────────────────

@router.get("/users/pending")
async def list_pending(_admin: dict = Depends(_require_admin)):
    return {"users": db.list_pending_users()}


@router.get("/users")
async def list_users(_admin: dict = Depends(_require_admin)):
    db_users = db.list_users()
    doc_counts = db.get_user_doc_counts()

    db_enriched = [
        {**u, "source": "database", "doc_count": doc_counts.get(u["email"], 0)}
        for u in db_users
    ]

    return {"users": db_enriched}


class CreateUserRequest(BaseModel):
    name:     str
    email:    str
    password: str
    role:     str = "banking"


@router.post("/users", status_code=201)
async def create_user(body: CreateUserRequest, _admin: dict = Depends(_require_admin)):
    email = body.email.strip().lower()
    if body.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Choose from: {', '.join(VALID_ROLES)}")
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    if db.get_user(email):
        raise HTTPException(status_code=409, detail="Email already registered")

    # Create in Keycloak immediately enabled (admin-created users skip approval)
    kc_id = ""
    try:
        kc_id = keycloak_admin.create_keycloak_user(email, body.name.strip(), body.password, body.role)
        keycloak_admin.enable_keycloak_user(kc_id)
    except Exception as e:
        print(f"[create_user] Keycloak user creation failed for {email}: {e}")

    db.insert_user({
        "email":           email,
        "name":            body.name.strip(),
        "role":            body.role,
        "hashed_password": pwd_context.hash(body.password),
        "created_at":      datetime.utcnow().isoformat() + 'Z',
        "status":          "approved",
        "keycloak_id":     kc_id,
    })
    return {"email": email, "name": body.name.strip(), "role": body.role, "status": "approved"}


class RoleUpdate(BaseModel):
    role: str


@router.patch("/users/{email}/role")
async def update_user_role(email: str, body: RoleUpdate, _admin: dict = Depends(_require_admin)):
    if body.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Choose from: {', '.join(VALID_ROLES)}")
    user = db.get_user(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    db.update_user_role(email, body.role)
    return {"message": f"Role updated to '{body.role}' for {email}"}


@router.delete("/users/{email}")
async def delete_user(email: str, admin: dict = Depends(_require_admin)):
    if email == admin.get("email"):
        raise HTTPException(status_code=400, detail="Cannot delete your own account")
    user = db.get_user(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    kc_id = user.get("keycloak_id") or ""
    if kc_id:
        try:
            keycloak_admin.delete_keycloak_user(kc_id)
        except Exception as e:
            print(f"[delete_user] Keycloak deletion failed for {email}: {e}")

    db.delete_user(email)
    return {"message": f"User {email} deleted"}


@router.post("/users/{email}/approve")
async def approve_user(email: str, _admin: dict = Depends(_require_admin)):
    user = db.get_user(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Enable in Keycloak so the user can log in via SSO
    kc_id = user.get("keycloak_id") or ""
    if kc_id:
        try:
            keycloak_admin.enable_keycloak_user(kc_id)
        except Exception as e:
            print(f"[approve_user] Keycloak enable failed for {email}: {e}")
    else:
        # User was registered before Keycloak sync — look them up and enable
        try:
            kc_id = keycloak_admin.get_keycloak_user_id(email) or ""
            if kc_id:
                keycloak_admin.enable_keycloak_user(kc_id)
                db.update_user_keycloak_id(email, kc_id)
        except Exception as e:
            print(f"[approve_user] Keycloak lookup/enable failed for {email}: {e}")

    db.approve_user(email)
    return {"message": f"User {email} approved"}


@router.post("/users/{email}/reject")
async def reject_user(email: str, _admin: dict = Depends(_require_admin)):
    user = db.get_user(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Disable in Keycloak (preserves audit trail — can be re-approved later)
    kc_id = user.get("keycloak_id") or ""
    if kc_id:
        try:
            keycloak_admin.disable_keycloak_user(kc_id)
        except Exception as e:
            print(f"[reject_user] Keycloak disable failed for {email}: {e}")

    db.update_user_status(email, "rejected")
    return {"message": f"User {email} rejected"}


# ── Documents ─────────────────────────────────────────────────────────────────

@router.get("/documents")
async def list_all_documents(
    search: str = "",
    status_filter: str = "",
    limit: int = 50,
    offset: int = 0,
    _admin: dict = Depends(_require_admin),
):
    docs = db.list_documents(search=search, status_filter=status_filter, limit=limit + offset, is_admin=True)
    return {"documents": docs[offset:offset + limit], "total": len(docs)}


@router.delete("/documents/{doc_id}")
async def delete_any_document(doc_id: str, _admin: dict = Depends(_require_admin)):
    doc = db.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    db.delete_document(doc_id)
    return {"message": f"Document {doc_id} deleted"}


# ── Activity Log ──────────────────────────────────────────────────────────────

@router.get("/activity")
async def get_activity(limit: int = 50, _admin: dict = Depends(_require_admin)):
    return {"activity": db.get_activity_log(limit=limit)}


# ── Email Settings ────────────────────────────────────────────────────────────

@router.get("/settings/email")
async def get_email_settings(_admin: dict = Depends(_require_admin)):
    cfg = db.get_email_config()
    cfg.pop("smtp_password", None)  # never return password
    configured = bool(db.get_setting("smtp_user"))
    return {**cfg, "configured": configured}


class EmailSettingsRequest(BaseModel):
    smtp_host:     str = "smtp.gmail.com"
    smtp_port:     str = "587"
    smtp_user:     str
    smtp_password: str = ""
    admin_email:   str
    app_url:       str = "http://localhost:3000"


@router.post("/settings/email")
async def save_email_settings(body: EmailSettingsRequest, _admin: dict = Depends(_require_admin)):
    db.set_setting("smtp_host",   body.smtp_host)
    db.set_setting("smtp_port",   body.smtp_port)
    db.set_setting("smtp_user",   body.smtp_user)
    db.set_setting("admin_email", body.admin_email)
    db.set_setting("app_url",     body.app_url)
    if body.smtp_password:
        db.set_setting("smtp_password", body.smtp_password)
    return {"ok": True, "message": "Email settings saved"}


@router.post("/settings/email/test")
async def test_email(_admin: dict = Depends(_require_admin)):
    from email_service import _send, _base
    cfg = db.get_email_config()
    if not cfg["smtp_user"] or not cfg["smtp_password"]:
        raise HTTPException(status_code=400, detail="Email not configured — fill in SMTP credentials first")
    content = """
    <h2 style="color:#e2e8f0;margin:0 0 8px">Test Email ✓</h2>
    <p style="color:#94a3b8;font-size:14px">DocAI email notifications are working correctly.</p>
    """
    _send(cfg["admin_email"], "[DocAI] Test email", _base(content))
    return {"ok": True, "message": f"Test email sent to {cfg['admin_email']}"}
