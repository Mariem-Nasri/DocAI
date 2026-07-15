"""
routers/auth.py
──────────────────────────────────────────────────────────────────────────────
POST  /auth/token     — OAuth2 password flow → JWT
POST  /auth/register  — create a new account
GET   /auth/me        — return current user profile
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr

from auth import (
    authenticate_user,
    create_access_token,
    pwd_context,
    oauth2_scheme,
    get_current_user,
)
import database as db
from email_service import notify_admin_new_user, ADMIN_EMAIL
from template_registry import ROLE_TEMPLATES
import keycloak_admin

router = APIRouter()

ALLOWED_ROLES = list(ROLE_TEMPLATES.keys())


class RegisterRequest(BaseModel):
    name:     str
    email:    str
    password: str
    role:     str = "banking"


@router.post("/register", status_code=201)
async def register(body: RegisterRequest):
    """Create a new user account in both Keycloak (disabled) and PostgreSQL (pending)."""
    email = body.email.strip().lower()

    if body.role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role. Choose from: {ALLOWED_ROLES}",
        )
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    existing = db.get_user(email)
    if existing:
        if existing.get("status") == "rejected":
            raise HTTPException(
                status_code=403,
                detail="Your registration was previously rejected. Contact an administrator.",
            )
        raise HTTPException(status_code=409, detail="Email already registered")

    # 1. Create in Keycloak (disabled — won't be able to log in until admin approves)
    kc_id = ""
    try:
        kc_id = keycloak_admin.create_keycloak_user(email, body.name.strip(), body.password, body.role)
    except Exception as e:
        print(f"[register] Keycloak user creation failed: {e}")
        raise HTTPException(
            status_code=502,
            detail=f"Could not create account: {e}",
        )

    # 2. Create in PostgreSQL (pending approval)
    db.insert_user({
        "email":           email,
        "name":            body.name.strip(),
        "role":            body.role,
        "hashed_password": pwd_context.hash(body.password),
        "created_at":      datetime.utcnow().isoformat() + 'Z',
        "status":          "pending",
        "keycloak_id":     kc_id,
    })

    # Notify admin via email
    notify_admin_new_user(body.name.strip(), email, body.role)

    # In-app notification for admin
    try:
        db.create_notification({
            "id":         str(uuid.uuid4()),
            "user_email": ADMIN_EMAIL,
            "title":      "New user pending approval",
            "message":    f"{body.name.strip()} ({email}) registered as {body.role} and needs your approval.",
            "type":       "approval",
            "created_at": datetime.utcnow().isoformat() + 'Z',
        })
    except Exception:
        pass

    return {"pending": True, "message": "Account created — awaiting admin approval before you can log in."}


@router.post("/token")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou mot de passe incorrect",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.get("status") == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is awaiting admin approval.",
        )
    token = create_access_token({"sub": user["email"]})
    return {
        "access_token": token,
        "token_type":   "bearer",
        "user": {
            "email": user["email"],
            "name":  user["name"],
            "role":  user["role"],
        },
    }


@router.get("/me")
async def get_me(token: str = Depends(oauth2_scheme)):
    user = get_current_user(token)
    full = db.get_user(user["email"]) or {}
    return {
        **user,
        "notify_doc_complete": full.get("notify_doc_complete", True),
        "notify_doc_error":    full.get("notify_doc_error", True),
    }


class ProfileUpdate(BaseModel):
    name:                str | None = None
    current_password:    str | None = None
    new_password:        str | None = None
    notify_doc_complete: bool | None = None
    notify_doc_error:    bool | None = None


@router.put("/profile")
async def update_profile(body: ProfileUpdate, token: str = Depends(oauth2_scheme)):
    me = get_current_user(token)
    user = db.get_user(me["email"])

    updates = {}

    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        updates["name"] = name

    if body.new_password is not None:
        if not body.current_password:
            raise HTTPException(status_code=400, detail="Current password required to set a new one")
        if not pwd_context.verify(body.current_password, user["hashed_password"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        if len(body.new_password) < 6:
            raise HTTPException(status_code=400, detail="New password must be at least 6 characters")
        updates["hashed_password"] = pwd_context.hash(body.new_password)

    if body.notify_doc_complete is not None:
        updates["notify_doc_complete"] = body.notify_doc_complete
    if body.notify_doc_error is not None:
        updates["notify_doc_error"] = body.notify_doc_error

    if updates:
        db.update_user_profile(me["email"], updates)

    updated = db.get_user(me["email"])
    return {
        "email": updated["email"],
        "name":  updated["name"],
        "role":  updated["role"],
        "notify_doc_complete": updated.get("notify_doc_complete", True),
        "notify_doc_error":    updated.get("notify_doc_error", True),
    }
