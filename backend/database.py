"""
database.py
──────────────────────────────────────────────────────────────────────────────
PostgreSQL helpers for document tracking.
Schema:
  documents   – one row per uploaded document, tracks pipeline state
  users       – registered users
"""

import os
from contextlib import contextmanager
from datetime import datetime
import psycopg2
import psycopg2.extras
from psycopg2 import pool as pg_pool

DATABASE_URL = os.environ.get("DATABASE_URL") or (
    "postgresql://{user}:{password}@{host}:{port}/{name}".format(
        user     = os.environ.get("DB_USER",     "admin"),
        password = os.environ.get("DB_PASSWORD", ""),
        host     = os.environ.get("DB_HOST",     "localhost"),
        port     = os.environ.get("DB_PORT",     "5432"),
        name     = os.environ.get("DB_NAME",     "docai"),
    )
)

_pool: pg_pool.ThreadedConnectionPool | None = None

def _get_pool() -> pg_pool.ThreadedConnectionPool:
    global _pool
    if _pool is None:
        _pool = pg_pool.ThreadedConnectionPool(2, 10, DATABASE_URL)
    return _pool

@contextmanager
def get_conn():
    """Yield a pooled connection, commit on success, rollback on error, always return to pool."""
    conn = _get_pool().getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _get_pool().putconn(conn)

DEFAULT_USERS = [
    {
        "email":           "mariem@vermeg.com",
        "name":            "Mariem Nasri",
        "role":            "banking",
        "hashed_password": "$2b$12$SK/aDO6SnkWlPNkszxym1.pk.VBJVAk786duE34DrYMpFtZoxwYqq",
        "status":          "approved",
    },
    {
        "email":           "admin@vermeg.com",
        "name":            "Admin VERMEG",
        "role":            "admin",
        "hashed_password": "$2b$12$x2SRugsvGe.MHd/9qPdQle3.0X2ptPx3I7nkWxy3X9rT2CJslVFBG",
        "status":          "approved",
    },
    {
        "email":           "insurance@vermeg.com",
        "name":            "Insurance Analyst",
        "role":            "insurance",
        "hashed_password": "$2b$12$eW4frUtDdhZYeGQyquEJeOHBY54ILd5ydCjMDYTc30NZXltFx4Djm",
        "status":          "approved",
    },
    {
        "email":           "compliance@vermeg.com",
        "name":            "Compliance Officer",
        "role":            "compliance",
        "hashed_password": "$2b$12$aEVehQLeFiQOIvSQckrs.eoNkZdMmcglO.a.Ys5ACFksC9bQytcDm",
        "status":          "approved",
    },
]


def bootstrap_default_users():
    now = datetime.utcnow().isoformat() + 'Z'
    for user in DEFAULT_USERS:
        if not get_user(user["email"]):
            insert_user({
                **user,
                "created_at": user.get("created_at") or now,
            })


def init_db():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    email           TEXT PRIMARY KEY,
                    name            TEXT NOT NULL,
                    role            TEXT NOT NULL DEFAULT 'banking',
                    hashed_password TEXT NOT NULL,
                    created_at      TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS notifications (
                    id         TEXT PRIMARY KEY,
                    user_email TEXT NOT NULL,
                    title      TEXT NOT NULL,
                    message    TEXT NOT NULL,
                    type       TEXT DEFAULT 'info',
                    read       BOOLEAN DEFAULT FALSE,
                    created_at TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id               TEXT PRIMARY KEY,
                    name             TEXT NOT NULL,
                    document_type    TEXT DEFAULT 'financial',
                    status           TEXT DEFAULT 'pending',
                    pipeline_step    TEXT DEFAULT '',
                    progress         REAL DEFAULT 0,
                    created_at       TEXT,
                    completed_at     TEXT,
                    error_msg        TEXT,
                    pdf_path         TEXT,
                    keys_path        TEXT,
                    ocr_path         TEXT,
                    results_path     TEXT,
                    total_keys       INTEGER DEFAULT 0,
                    processed_keys   INTEGER DEFAULT 0,
                    avg_confidence   REAL DEFAULT 0,
                    total_pages      INTEGER DEFAULT 0,
                    backend          TEXT DEFAULT 'groq',
                    groq_api_key     TEXT DEFAULT '',
                    user_email       TEXT DEFAULT '',
                    user_role        TEXT DEFAULT '',
                    doc_subtype      TEXT DEFAULT '',
                    ocr_quality      TEXT DEFAULT 'high'
                )
            """)
            for col, definition in [
                ("user_email",    "TEXT DEFAULT ''"),
                ("user_role",     "TEXT DEFAULT ''"),
                ("doc_subtype",   "TEXT DEFAULT ''"),
                ("ocr_quality",   "TEXT DEFAULT 'high'"),
                ("notify_email",  "BOOLEAN DEFAULT FALSE"),
                ("ocr_tokens",    "INTEGER DEFAULT 0"),
                ("ocr_cost",      "REAL DEFAULT 0"),
                ("pipeline_stats","TEXT DEFAULT '{}'"),
                ("ollama_model",  "TEXT DEFAULT ''"),
            ]:
                cur.execute(
                    f"ALTER TABLE documents ADD COLUMN IF NOT EXISTS {col} {definition}"
                )
            # users table migrations
            cur.execute(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'approved'"
            )
            cur.execute(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS notify_doc_complete BOOLEAN DEFAULT TRUE"
            )
            cur.execute(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS notify_doc_error BOOLEAN DEFAULT TRUE"
            )
            cur.execute(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS keycloak_id TEXT DEFAULT ''"
            )
            cur.execute(
                "ALTER TABLE notifications ADD COLUMN IF NOT EXISTS document_id TEXT"
            )
        conn.commit()
    bootstrap_default_users()


def reset_stale_documents():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE documents SET status='error', "
                "error_msg='Pipeline interrupted — server was restarted', "
                "pipeline_step='', progress=0 WHERE status='processing'"
            )
        conn.commit()


# ── CRUD ──────────────────────────────────────────────────────────────────────

def insert_document(doc: dict):
    with get_conn() as conn:
        with conn.cursor() as cur:
            doc.setdefault("ollama_model", "")
            cur.execute("""
                INSERT INTO documents
                    (id, name, document_type, status, pipeline_step, progress,
                     created_at, pdf_path, keys_path, backend, groq_api_key,
                     user_email, user_role, doc_subtype, ocr_quality, ollama_model)
                VALUES
                    (%(id)s, %(name)s, %(document_type)s, %(status)s, %(pipeline_step)s,
                     %(progress)s, %(created_at)s, %(pdf_path)s, %(keys_path)s,
                     %(backend)s, %(groq_api_key)s, %(user_email)s, %(user_role)s,
                     %(doc_subtype)s, %(ocr_quality)s, %(ollama_model)s)
            """, doc)
        conn.commit()


def update_document(doc_id: str, fields: dict):
    if not fields:
        return
    assignments = ", ".join(f"{k} = %({k})s" for k in fields)
    fields["doc_id"] = doc_id
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE documents SET {assignments} WHERE id = %(doc_id)s",
                fields,
            )
        conn.commit()


def get_document(doc_id: str) -> dict | None:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM documents WHERE id = %s", (doc_id,))
            row = cur.fetchone()
    return dict(row) if row else None


def list_documents(search: str = "", status_filter: str = "", limit: int = 100,
                   user_email: str = "", is_admin: bool = False) -> list:
    query = "SELECT * FROM documents WHERE 1=1"
    params: list = []
    if not is_admin and user_email:
        query += " AND user_email = %s"
        params.append(user_email)
    if search:
        query += " AND name ILIKE %s"
        params.append(f"%{search}%")
    if status_filter and status_filter != "all":
        query += " AND status = %s"
        params.append(status_filter)
    query += " ORDER BY created_at DESC LIMIT %s"
    params.append(limit)
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def get_user(email: str) -> dict | None:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM users WHERE email = %s", (email,))
            row = cur.fetchone()
    return dict(row) if row else None


def insert_user(user: dict):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO users (email, name, role, hashed_password, created_at, status, keycloak_id)
                VALUES (%(email)s, %(name)s, %(role)s, %(hashed_password)s, %(created_at)s, %(status)s, %(keycloak_id)s)
            """, {
                **user,
                "status":      user.get("status", "approved"),
                "keycloak_id": user.get("keycloak_id", ""),
            })
        conn.commit()


def update_user_status(email: str, status: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET status = %s WHERE email = %s", (status, email))
        conn.commit()


def update_user_keycloak_id(email: str, kc_id: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET keycloak_id = %s WHERE email = %s", (kc_id, email))
        conn.commit()


def list_users() -> list:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT email, name, role, created_at, status, keycloak_id FROM users ORDER BY created_at DESC"
            )
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def update_user_profile(email: str, updates: dict):
    allowed = {"name", "hashed_password", "notify_doc_complete", "notify_doc_error"}
    fields  = {k: v for k, v in updates.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = %s" for k in fields)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE users SET {set_clause} WHERE email = %s",
                [*fields.values(), email],
            )
        conn.commit()


def update_user_role(email: str, new_role: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET role = %s WHERE email = %s", (new_role, email))
        conn.commit()


def delete_user(email: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE email = %s", (email,))
        conn.commit()


def list_pending_users() -> list:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT email, name, role, created_at FROM users WHERE status = 'pending' ORDER BY created_at DESC"
            )
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def approve_user(email: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET status = 'approved' WHERE email = %s", (email,))
        conn.commit()


def reject_user(email: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE email = %s", (email,))
        conn.commit()


def get_user_doc_counts() -> dict:
    """Return {email: count} for all users."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_email, COUNT(*) FROM documents WHERE user_email != '' GROUP BY user_email"
            )
            rows = cur.fetchall()
    return {r[0]: r[1] for r in rows}


def get_activity_log(limit: int = 50) -> list:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """SELECT id, name, status, user_email, user_role, doc_subtype,
                          created_at, completed_at, error_msg
                   FROM documents
                   ORDER BY created_at DESC
                   LIMIT %s""",
                (limit,)
            )
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def delete_document(doc_id: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
        conn.commit()


def get_stats(user_email: str = "", is_admin: bool = False) -> dict:
    from datetime import datetime

    scope_clause = "" if (is_admin or not user_email) else " AND user_email = %s"
    scope_params = [] if (is_admin or not user_email) else [user_email]

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM documents WHERE 1=1{scope_clause}", scope_params)
            total = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(*) FROM documents WHERE status = 'completed'{scope_clause}", scope_params)
            completed = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(*) FROM documents WHERE status = 'processing'{scope_clause}", scope_params)
            processing = cur.fetchone()[0]

            cur.execute(f"SELECT AVG(avg_confidence) FROM documents WHERE status = 'completed'{scope_clause}", scope_params)
            avg_conf_row = cur.fetchone()[0]

            cur.execute(
                f"SELECT created_at, completed_at, total_keys FROM documents "
                f"WHERE status = 'completed' AND completed_at IS NOT NULL{scope_clause}",
                scope_params
            )
            processing_data = cur.fetchall()

            cur.execute(
                f"SELECT document_type, COUNT(*) as cnt FROM documents WHERE 1=1{scope_clause} GROUP BY document_type",
                scope_params
            )
            by_type = cur.fetchall()

            cur.execute(f"SELECT COUNT(*) FROM documents WHERE status = 'error'{scope_clause}", scope_params)
            error_count = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(*) FROM documents WHERE pipeline_step = 'error_ocr'{scope_clause}", scope_params)
            ocr_fail_count = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(*) FROM documents WHERE pipeline_step = 'error_agents'{scope_clause}", scope_params)
            agent_fail_count = cur.fetchone()[0]

            cur.execute(f"SELECT COALESCE(SUM(ocr_tokens), 0), COALESCE(SUM(ocr_cost), 0) FROM documents WHERE 1=1{scope_clause}", scope_params)
            tokens_row = cur.fetchone()
            total_ocr_tokens = int(tokens_row[0])
            total_ocr_cost   = round(float(tokens_row[1]), 6)

            cur.execute(f"SELECT COALESCE(AVG(ocr_cost), 0) FROM documents WHERE ocr_cost > 0{scope_clause}", scope_params)
            avg_ocr_cost = round(float(cur.fetchone()[0]), 6)

    avg_processing_time = 0
    if processing_data:
        total_time = 0
        total_fields = 0
        for row in processing_data:
            try:
                created      = datetime.fromisoformat(row[0])
                completed_dt = datetime.fromisoformat(row[1])
                duration     = (completed_dt - created).total_seconds()
                total_time  += duration
                total_fields += row[2] or 0
            except Exception:
                pass
        avg_processing_time = round(total_time / total_fields if total_fields > 0 else 0, 2)

    success_rate = round((completed / total * 100) if total > 0 else 0, 1)
    error_rate   = round((error_count / total * 100) if total > 0 else 0, 1)
    ocr_fail_rate   = round((ocr_fail_count / error_count * 100) if error_count > 0 else 0, 1)
    agent_fail_rate = round((agent_fail_count / error_count * 100) if error_count > 0 else 0, 1)

    return {
        "total_documents":     total,
        "success_rate":        success_rate,
        "avg_processing_time": avg_processing_time,
        "processing_count":    processing,
        "avg_confidence":      round(avg_conf_row or 0, 3),
        "by_type":             {r[0]: r[1] for r in by_type},
        "error_count":         error_count,
        "error_rate":          error_rate,
        "ocr_fail_count":      ocr_fail_count,
        "agent_fail_count":    agent_fail_count,
        "total_ocr_tokens":    total_ocr_tokens,
        "total_ocr_cost":      total_ocr_cost,
        "avg_ocr_cost":        avg_ocr_cost,
        "ocr_fail_rate":       ocr_fail_rate,
        "agent_fail_rate":     agent_fail_rate,
    }


# ── Notifications ─────────────────────────────────────────────────────────────

def create_notification(notif: dict):
    notif = {"document_id": None, **notif}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO notifications (id, user_email, title, message, type, read, created_at, document_id)
                VALUES (%(id)s, %(user_email)s, %(title)s, %(message)s, %(type)s, FALSE, %(created_at)s, %(document_id)s)
            """, notif)
        conn.commit()


def get_notifications(user_email: str, unread_only: bool = False) -> list:
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            if unread_only:
                cur.execute(
                    "SELECT * FROM notifications WHERE user_email = %s AND read = FALSE ORDER BY created_at DESC LIMIT 50",
                    (user_email,)
                )
            else:
                cur.execute(
                    "SELECT * FROM notifications WHERE user_email = %s ORDER BY created_at DESC LIMIT 50",
                    (user_email,)
                )
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def count_unread(user_email: str) -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM notifications WHERE user_email = %s AND read = FALSE",
                (user_email,)
            )
            return cur.fetchone()[0]


def mark_notification_read(notif_id: str, user_email: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE notifications SET read = TRUE WHERE id = %s AND user_email = %s",
                (notif_id, user_email)
            )
        conn.commit()


def mark_all_read(user_email: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE notifications SET read = TRUE WHERE user_email = %s",
                (user_email,)
            )
        conn.commit()


# ── App Settings ──────────────────────────────────────────────────────────────

def get_setting(key: str, default: str = "") -> str:
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT value FROM app_settings WHERE key = %s", (key,))
                row = cur.fetchone()
        return row[0] if row else default
    except Exception:
        return default


def set_setting(key: str, value: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO app_settings (key, value) VALUES (%s, %s)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
            """, (key, value))
        conn.commit()


def get_email_config() -> dict:
    import os
    return {
        "smtp_host":     get_setting("smtp_host")     or os.environ.get("SMTP_HOST",    "smtp.gmail.com"),
        "smtp_port":     get_setting("smtp_port")     or os.environ.get("SMTP_PORT",    "587"),
        "smtp_user":     get_setting("smtp_user")     or os.environ.get("SMTP_USER",    ""),
        "smtp_password": get_setting("smtp_password") or os.environ.get("SMTP_PASSWORD",""),
        "admin_email":   get_setting("admin_email")   or os.environ.get("ADMIN_EMAIL",  "admin@vermeg.com"),
        "app_url":       get_setting("app_url")       or os.environ.get("APP_URL",      "http://localhost:3000"),
    }
