"""
auth.py
──────────────────────────────────────────────────────────────────────────────
JWT authentication with role-based access.

Roles:
  banking    → can upload: ISDA, Loan Agreement, Credit Agreement
  insurance  → can upload: Insurance Policy, Invoice, Settlement
  compliance → can upload: Compliance Report, Risk Assessment, Audit Report
"""

from datetime import datetime, timedelta
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from keycloak import KEYCLOAK_ISSUER, KEYCLOAK_ISSUER_EXTERNAL, KEYCLOAK_REALM, decode_keycloak_token

# ── Config ────────────────────────────────────────────────────────────────────
SECRET_KEY  = "docai-vermeg-secret-2025-xK9#mP2@nL5"
ALGORITHM   = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 8   # 8 hours

pwd_context   = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")

# ── Users DB (extend to DB later) ────────────────────────────────────────────
# Passwords are pre-hashed to avoid hashing at import time.
# To regenerate: python3 -c "from passlib.context import CryptContext; c=CryptContext(schemes=['bcrypt']); print(c.hash('yourpassword'))"
USERS_DB = {
    "mariem@vermeg.com": {
        "email":           "mariem@vermeg.com",
        "name":            "Mariem Nasri",
        "role":            "banking",
        "hashed_password": "$2b$12$SK/aDO6SnkWlPNkszxym1.pk.VBJVAk786duE34DrYMpFtZoxwYqq",  # vermeg2025
    },
    "admin@vermeg.com": {
        "email":           "admin@vermeg.com",
        "name":            "Admin VERMEG",
        "role":            "admin",
        "hashed_password": "$2b$12$x2SRugsvGe.MHd/9qPdQle3.0X2ptPx3I7nkWxy3X9rT2CJslVFBG",  # admin2025
    },
    "insurance@vermeg.com": {
        "email":           "insurance@vermeg.com",
        "name":            "Insurance Analyst",
        "role":            "insurance",
        "hashed_password": "$2b$12$eW4frUtDdhZYeGQyquEJeOHBY54ILd5ydCjMDYTc30NZXltFx4Djm",  # insurance2025
    },
    "compliance@vermeg.com": {
        "email":           "compliance@vermeg.com",
        "name":            "Compliance Officer",
        "role":            "compliance",
        "hashed_password": "$2b$12$aEVehQLeFiQOIvSQckrs.eoNkZdMmcglO.a.Ys5ACFksC9bQytcDm",  # compliance2025
    },
}


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def _lookup_user(email: str) -> Optional[dict]:
    """Return user dict from DB first, then fall back to hardcoded USERS_DB."""
    import database as db
    row = db.get_user(email)
    if row:
        return row
    return USERS_DB.get(email)


def authenticate_user(email: str, password: str) -> Optional[dict]:
    user = _lookup_user(email)
    if not user:
        return None
    if not verify_password(password, user["hashed_password"]):
        return None
    return user


def create_access_token(data: dict) -> str:
    payload = data.copy()
    payload["exp"] = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        try:
            return decode_keycloak_token(token)
        except JWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token invalide ou expiré",
                headers={"WWW-Authenticate": "Bearer"},
            )


def _extract_keycloak_role(payload: dict) -> str:
    role_candidates = []
    realm_access = payload.get("realm_access")
    if isinstance(realm_access, dict):
        role_candidates.extend(realm_access.get("roles", []) or [])

    resource_access = payload.get("resource_access")
    if isinstance(resource_access, dict):
        for resource in resource_access.values():
            if isinstance(resource, dict):
                role_candidates.extend(resource.get("roles", []) or [])

    if isinstance(payload.get("roles"), list):
        role_candidates.extend(payload.get("roles"))

    for role in role_candidates:
        if role in {"banking", "insurance", "compliance", "admin"}:
            return role
    return role_candidates[0] if role_candidates else "banking"


def get_current_user(token: str) -> dict:
    payload = decode_token(token)
    iss = payload.get("iss") or ""
    _is_keycloak = (
        iss.startswith(KEYCLOAK_ISSUER) or
        iss.startswith(KEYCLOAK_ISSUER_EXTERNAL) or
        f"/realms/{KEYCLOAK_REALM}" in iss
    )
    if _is_keycloak:
        email = payload.get("email") or payload.get("preferred_username") or payload.get("sub")
        if not email:
            raise HTTPException(status_code=401, detail="Utilisateur introuvable")
        return {
            "email": email,
            "name": payload.get("name") or payload.get("preferred_username") or email,
            "role": _extract_keycloak_role(payload),
        }

    email: str = payload.get("sub")
    if not email:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable")
    user = _lookup_user(email)
    if not user:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable")
    user = dict(user)
    user.pop("hashed_password", None)
    return user
