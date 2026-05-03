"""
email_service.py
──────────────────────────────────────────────────────────────────────────────
SMTP email sending for DocAI.

Configure via environment variables:
  SMTP_HOST      — default: smtp.gmail.com
  SMTP_PORT      — default: 587
  SMTP_USER      — your Gmail / SMTP address
  SMTP_PASSWORD  — Gmail App Password (not your account password)
  ADMIN_EMAIL    — who receives new-user approval requests
"""

import os
import smtplib
import threading
from email.mime.multipart import MIMEMultipart
from email.mime.text      import MIMEText

# Fallback values (used if DB config is not set)
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@vermeg.com")


def _get_cfg():
    """Load email config from DB (with env fallback). Always fresh."""
    try:
        from database import get_email_config
        return get_email_config()
    except Exception:
        return {
            "smtp_host":     os.environ.get("SMTP_HOST",     "smtp.gmail.com"),
            "smtp_port":     os.environ.get("SMTP_PORT",     "587"),
            "smtp_user":     os.environ.get("SMTP_USER",     ""),
            "smtp_password": os.environ.get("SMTP_PASSWORD", ""),
            "admin_email":   os.environ.get("ADMIN_EMAIL",   "admin@vermeg.com"),
            "app_url":       os.environ.get("APP_URL",        "http://localhost:3000"),
        }


def _send(to: str, subject: str, html: str):
    """Send an email — fires in a daemon thread so it never blocks the request."""
    def _worker():
        cfg = _get_cfg()
        smtp_user = cfg["smtp_user"]
        smtp_pass = cfg["smtp_password"]
        if not smtp_user or not smtp_pass:
            return  # not configured — skip silently
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"]    = f"DocAI Platform <{smtp_user}>"
            msg["To"]      = to
            msg.attach(MIMEText(html, "html"))
            with smtplib.SMTP(cfg["smtp_host"], int(cfg["smtp_port"])) as server:
                server.ehlo()
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.sendmail(smtp_user, to, msg.as_string())
        except Exception as e:
            print(f"[email] Failed to send to {to}: {e}")

    threading.Thread(target=_worker, daemon=True).start()


def _base(content: str) -> str:
    return f"""
    <div style="font-family:Inter,sans-serif;background:#0f172a;padding:40px 0;min-height:100vh">
      <div style="max-width:540px;margin:0 auto;background:#1e293b;border-radius:16px;overflow:hidden;border:1px solid rgba(255,255,255,0.08)">
        <div style="background:linear-gradient(135deg,#00a76f,#00875a);padding:28px 32px;display:flex;align-items:center;gap:12px">
          <div style="font-size:28px">🧠</div>
          <div>
            <div style="color:#fff;font-size:20px;font-weight:700">DocAI Platform</div>
            <div style="color:rgba(255,255,255,0.7);font-size:13px">VERMEG — AI Document Processing</div>
          </div>
        </div>
        <div style="padding:32px">
          {content}
        </div>
        <div style="padding:20px 32px;border-top:1px solid rgba(255,255,255,0.06);text-align:center;color:#475569;font-size:12px">
          DocAI Platform · VERMEG PFE 2025–2026
        </div>
      </div>
    </div>
    """


def notify_admin_new_user(user_name: str, user_email: str, user_role: str):
    """Email the admin when a new user registers and needs approval."""
    cfg = _get_cfg()
    app_url     = cfg["app_url"]
    admin_email = cfg["admin_email"]
    content = f"""
    <h2 style="color:#e2e8f0;margin:0 0 8px">New Registration Request</h2>
    <p style="color:#94a3b8;margin:0 0 24px;font-size:14px">A new user is waiting for your approval to access DocAI.</p>

    <div style="background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.08);border-radius:10px;padding:20px;margin-bottom:24px">
      <div style="display:flex;gap:12px;margin-bottom:12px">
        <span style="color:#64748b;font-size:13px;width:60px">Name</span>
        <span style="color:#e2e8f0;font-size:13px;font-weight:600">{user_name}</span>
      </div>
      <div style="display:flex;gap:12px;margin-bottom:12px">
        <span style="color:#64748b;font-size:13px;width:60px">Email</span>
        <span style="color:#58a6ff;font-size:13px">{user_email}</span>
      </div>
      <div style="display:flex;gap:12px">
        <span style="color:#64748b;font-size:13px;width:60px">Role</span>
        <span style="background:#00a76f22;color:#00a76f;border:1px solid #00a76f44;border-radius:20px;padding:2px 10px;font-size:12px;font-weight:600">{user_role}</span>
      </div>
    </div>

    <a href="{app_url}/admin"
       style="display:inline-block;background:linear-gradient(135deg,#00a76f,#00875a);color:#fff;text-decoration:none;padding:12px 28px;border-radius:8px;font-weight:600;font-size:14px">
      Review in Admin Panel →
    </a>
    """
    _send(admin_email, f"[DocAI] New user pending approval: {user_name}", _base(content))


def notify_user_doc_complete(user_email: str, user_name: str, doc_name: str, doc_id: str):
    """Email the user when their document finishes processing."""
    app_url = _get_cfg()["app_url"]
    content = f"""
    <h2 style="color:#e2e8f0;margin:0 0 8px">Document Processing Complete ✓</h2>
    <p style="color:#94a3b8;margin:0 0 24px;font-size:14px">Hi {user_name}, your document has been successfully processed.</p>

    <div style="background:rgba(0,167,111,0.08);border:1px solid rgba(0,167,111,0.2);border-radius:10px;padding:20px;margin-bottom:24px">
      <div style="color:#64748b;font-size:12px;text-transform:uppercase;letter-spacing:1px;margin-bottom:8px">Document</div>
      <div style="color:#e2e8f0;font-size:15px;font-weight:600">📄 {doc_name}</div>
    </div>

    <a href="{app_url}/documents/{doc_id}/results"
       style="display:inline-block;background:linear-gradient(135deg,#00a76f,#00875a);color:#fff;text-decoration:none;padding:12px 28px;border-radius:8px;font-weight:600;font-size:14px">
      View Results →
    </a>
    """
    _send(user_email, f"[DocAI] Processing complete: {doc_name}", _base(content))


def notify_user_doc_error(user_email: str, user_name: str, doc_name: str):
    """Email the user when their document processing fails."""
    app_url = _get_cfg()["app_url"]
    content = f"""
    <h2 style="color:#e2e8f0;margin:0 0 8px">Processing Failed</h2>
    <p style="color:#94a3b8;margin:0 0 24px;font-size:14px">Hi {user_name}, unfortunately there was an error processing your document.</p>

    <div style="background:rgba(239,68,68,0.08);border:1px solid rgba(239,68,68,0.2);border-radius:10px;padding:20px;margin-bottom:24px">
      <div style="color:#64748b;font-size:12px;text-transform:uppercase;letter-spacing:1px;margin-bottom:8px">Document</div>
      <div style="color:#e2e8f0;font-size:15px;font-weight:600">📄 {doc_name}</div>
    </div>

    <p style="color:#94a3b8;font-size:13px;margin:0 0 20px">You can retry the analysis from your Documents page.</p>

    <a href="{app_url}/documents"
       style="display:inline-block;background:linear-gradient(135deg,#ef4444,#dc2626);color:#fff;text-decoration:none;padding:12px 28px;border-radius:8px;font-weight:600;font-size:14px">
      Go to Documents →
    </a>
    """
    _send(user_email, f"[DocAI] Processing failed: {doc_name}", _base(content))
