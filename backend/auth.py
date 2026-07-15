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
def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def _lookup_user(email: str) -> Optional[dict]:
    """Return user dict from DB only."""
    import database as db
    return db.get_user(email)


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
        role = _extract_keycloak_role(payload)
        name = payload.get("name") or payload.get("preferred_username") or email

        # Auto-sync: if this Keycloak user has never logged into DocAI before,
        # create their PostgreSQL record so they can use the app immediately.
        import database as _db
        existing = _db.get_user(email)
        if not existing:
            from datetime import datetime as _dt
            kc_sub = payload.get("sub", "")
            _db.insert_user({
                "email":           email,
                "name":            name,
                "role":            role,
                "hashed_password": "",          # no local password — SSO only
                "created_at":      _dt.utcnow().isoformat() + 'Z',
                "status":          "approved",  # already authenticated by Keycloak
                "keycloak_id":     kc_sub,
            })
        elif existing.get("status") not in ("approved",):
            raise HTTPException(
                status_code=403,
                detail="Your account is not yet approved. Please wait for admin approval.",
            )

        return {"email": email, "name": name, "role": role}

    email: str = payload.get("sub")
    if not email:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable")
    user = _lookup_user(email)
    if not user:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable")
    user = dict(user)
    user.pop("hashed_password", None)
    return user
