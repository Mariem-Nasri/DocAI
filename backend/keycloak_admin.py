"""
keycloak_admin.py
──────────────────────────────────────────────────────────────────────────────
Keycloak Admin REST API client.

Uses a confidential service-account client (admin-cli or a dedicated client)
with the realm-admin role to create / enable / disable / delete users.

Required environment variables:
  KEYCLOAK_URL                  — internal base URL  (default: http://keycloak:8080)
  KEYCLOAK_REALM                — realm name         (default: docai)
  KEYCLOAK_ADMIN_CLIENT_ID      — admin client id    (default: admin-cli)
  KEYCLOAK_ADMIN_CLIENT_SECRET  — admin client secret
"""

import os
import requests

KEYCLOAK_URL   = os.getenv("KEYCLOAK_URL",          "http://localhost:8080").rstrip("/")
REALM          = os.getenv("KEYCLOAK_REALM",         "docai")
ADMIN_USER     = os.getenv("KEYCLOAK_ADMIN_USER",    "admin")
ADMIN_PASSWORD = os.getenv("KEYCLOAK_ADMIN_PASSWORD", "admin2025")

_ADMIN_BASE = f"{KEYCLOAK_URL}/admin/realms/{REALM}"


def _get_admin_token() -> str:
    """Obtain a short-lived admin access token using Keycloak admin credentials."""
    resp = requests.post(
        f"{KEYCLOAK_URL}/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id":  "admin-cli",
            "username":   ADMIN_USER,
            "password":   ADMIN_PASSWORD,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def _headers() -> dict:
    return {"Authorization": f"Bearer {_get_admin_token()}", "Content-Type": "application/json"}


# ── User operations ───────────────────────────────────────────────────────────

def create_keycloak_user(email: str, name: str, password: str, role: str) -> str:
    """
    Create a user in Keycloak, initially disabled (pending admin approval).
    Returns the Keycloak user ID (UUID string).
    """
    parts     = name.strip().split(" ", 1)
    first     = parts[0]
    last      = parts[1] if len(parts) > 1 else ""

    payload = {
        "username":    email,
        "email":       email,
        "firstName":   first,
        "lastName":    last,
        "enabled":     False,   # blocked until admin approves
        "emailVerified": True,
        "credentials": [
            {"type": "password", "value": password, "temporary": False}
        ],
        "attributes": {"docai_role": [role]},
    }

    resp = requests.post(f"{_ADMIN_BASE}/users", headers=_headers(), json=payload, timeout=10)
    resp.raise_for_status()

    # Keycloak returns the new user URL in the Location header
    kc_id = resp.headers.get("Location", "").split("/")[-1]
    if not kc_id:
        raise RuntimeError("Keycloak did not return a user ID in Location header")

    # Assign realm role matching the docai role (banking / insurance / compliance / admin)
    _assign_realm_role(kc_id, role)

    return kc_id


def enable_keycloak_user(kc_user_id: str):
    """Enable a previously disabled Keycloak user (called on admin approval)."""
    resp = requests.put(
        f"{_ADMIN_BASE}/users/{kc_user_id}",
        headers=_headers(),
        json={"enabled": True},
        timeout=10,
    )
    resp.raise_for_status()


def disable_keycloak_user(kc_user_id: str):
    """Disable a Keycloak user (called on admin rejection — keeps audit trail)."""
    resp = requests.put(
        f"{_ADMIN_BASE}/users/{kc_user_id}",
        headers=_headers(),
        json={"enabled": False},
        timeout=10,
    )
    resp.raise_for_status()


def delete_keycloak_user(kc_user_id: str):
    """Permanently delete a Keycloak user."""
    resp = requests.delete(
        f"{_ADMIN_BASE}/users/{kc_user_id}",
        headers=_headers(),
        timeout=10,
    )
    resp.raise_for_status()


def get_keycloak_user_id(email: str) -> str | None:
    """Look up a Keycloak user by email and return their ID, or None if not found."""
    resp = requests.get(
        f"{_ADMIN_BASE}/users",
        headers=_headers(),
        params={"email": email, "exact": "true"},
        timeout=10,
    )
    resp.raise_for_status()
    users = resp.json()
    return users[0]["id"] if users else None


# ── Role assignment ───────────────────────────────────────────────────────────

def _assign_realm_role(kc_user_id: str, role_name: str):
    """Assign a realm-level role to a user. Silently skips if role doesn't exist."""
    try:
        # Look up role representation
        role_resp = requests.get(
            f"{_ADMIN_BASE}/roles/{role_name}",
            headers=_headers(),
            timeout=10,
        )
        if role_resp.status_code == 404:
            print(f"[keycloak_admin] realm role '{role_name}' not found — skipping assignment")
            return
        role_resp.raise_for_status()
        role_rep = role_resp.json()

        # Assign it
        requests.post(
            f"{_ADMIN_BASE}/users/{kc_user_id}/role-mappings/realm",
            headers=_headers(),
            json=[role_rep],
            timeout=10,
        ).raise_for_status()
    except Exception as e:
        print(f"[keycloak_admin] role assignment failed: {e}")
