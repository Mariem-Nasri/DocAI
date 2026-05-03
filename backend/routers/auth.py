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
    USERS_DB,
)
import database as db
from email_service import notify_admin_new_user, ADMIN_EMAIL
from template_registry import ROLE_TEMPLATES

router = APIRouter()

ALLOWED_ROLES = list(ROLE_TEMPLATES.keys())


class RegisterRequest(BaseModel):
    name:     str
    email:    str
    password: str
    role:     str = "banking"


@router.post("/register", status_code=201)
async def register(body: RegisterRequest):
    """Create a new user account."""
    email = body.email.strip().lower()

    if body.role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role. Choose from: {ALLOWED_ROLES}",
        )
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    # Check uniqueness in DB and hardcoded dict
    if db.get_user(email) or email in USERS_DB:
        raise HTTPException(status_code=409, detail="Email already registered")

    db.insert_user({
        "email":           email,
        "name":            body.name.strip(),
        "role":            body.role,
        "hashed_password": pwd_context.hash(body.password),
        "created_at":      datetime.utcnow().isoformat(),
        "status":          "pending",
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
            "created_at": datetime.utcnow().isoformat(),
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
    return get_current_user(token)
