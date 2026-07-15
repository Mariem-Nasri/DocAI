import os
from pathlib import Path

# Load .env before importing database or keycloak
_env_file = Path(__file__).parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import database as db
import keycloak_admin

def main():
    users = db.list_users()
    print(f"Checking {len(users)} users against Keycloak...")

    for u in users:
        email = u["email"]
        try:
            kc_id = keycloak_admin.get_keycloak_user_id(email)
        except Exception as e:
            print(f"[ERROR] Failed to query Keycloak for {email}: {e}")
            continue
        
        if kc_id:
            print(f"[OK] {email} already exists in Keycloak.")
            if not u.get("keycloak_id"):
                db.update_user_keycloak_id(email, kc_id)
        else:
            print(f"[SYNCING] {email} is missing from Keycloak. Creating...")
            temp_password = "TemporaryPassword123!" # Safe temporary password
            try:
                new_kc_id = keycloak_admin.create_keycloak_user(email, u["name"], temp_password, u["role"])
                if u.get("status") == "approved":
                    keycloak_admin.enable_keycloak_user(new_kc_id)
                db.update_user_keycloak_id(email, new_kc_id)
                print(f"  -> Successfully synced {email} to Keycloak.")
            except Exception as e:
                print(f"  -> Failed to sync {email}: {e}")

if __name__ == "__main__":
    main()
