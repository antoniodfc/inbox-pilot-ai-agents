"""API REST pour le dashboard web."""

import json
import logging
import secrets
import time

from fastapi import FastAPI, HTTPException, Request, Response, Depends
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import Config
from models import DraftStatus

logger = logging.getLogger("api")

app = FastAPI(title="Agent Fleet Dashboard", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory="static"), name="static")

_AUTH_ENABLED = bool(Config.DASHBOARD_SECRET)
_SESSION_COOKIE = "af_session"

# token -> expiry timestamp
_sessions: dict[str, float] = {}

# IP -> (attempt_count, window_start_timestamp)
_login_attempts: dict[str, tuple[int, float]] = {}
_MAX_ATTEMPTS = 5
_LOCKOUT_SECONDS = 900  # 15 minutes


def _check_auth(request: Request) -> bool:
    """Vérifie le cookie de session. Retourne True si auth désactivée ou token valide."""
    if not _AUTH_ENABLED:
        return True
    token = request.cookies.get(_SESSION_COOKIE, "")
    if not token:
        return False
    expiry = _sessions.get(token, 0)
    return time.time() < expiry


def require_auth(request: Request):
    """Dépendance FastAPI — lève 401 si non authentifié."""
    if not _check_auth(request):
        raise HTTPException(status_code=401, detail="Non authentifié")


def _login_page_html(error: str = "") -> str:
    error_block = f'<div class="err">{error}</div>' if error else ""
    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Agent Fleet — Login</title>
<style>
  body{{background:#0f1117;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;font-family:sans-serif;}}
  form{{background:#1a1d2e;padding:40px;border-radius:12px;border:1px solid #2d3148;display:flex;flex-direction:column;gap:16px;width:300px;}}
  h2{{color:#a78bfa;margin:0;font-size:18px;}}
  input{{background:#0f1117;border:1px solid #2d3148;color:#e2e8f0;padding:10px 14px;border-radius:6px;font-size:14px;outline:none;}}
  input:focus{{border-color:#a78bfa;}}
  button{{background:#4c1d95;color:#c4b5fd;border:none;padding:10px;border-radius:6px;font-size:14px;cursor:pointer;}}
  .err{{color:#f87171;font-size:13px;}}
</style></head>
<body><form method="POST" action="/login">
  <h2>🤖 Agent Fleet</h2>
  <input type="password" name="secret" placeholder="Secret token" autofocus />
  <button type="submit">Connexion</button>
  {error_block}
</form></body></html>"""


# ---- Auth ----

@app.get("/login", response_class=HTMLResponse)
async def login_page():
    return _login_page_html()


@app.post("/login")
async def login(request: Request):
    ip = request.client.host if request.client else "unknown"
    now = time.time()

    count, window_start = _login_attempts.get(ip, (0, now))
    if now - window_start > _LOCKOUT_SECONDS:
        count, window_start = 0, now

    if count >= _MAX_ATTEMPTS:
        remaining = int(_LOCKOUT_SECONDS - (now - window_start))
        return HTMLResponse(
            _login_page_html(f"Trop de tentatives. Réessaie dans {remaining // 60} min."),
            status_code=429,
        )

    form = await request.form()
    secret = str(form.get("secret", ""))

    if _AUTH_ENABLED and not secrets.compare_digest(secret, Config.DASHBOARD_SECRET):
        _login_attempts[ip] = (count + 1, window_start)
        return HTMLResponse(_login_page_html("Token incorrect."), status_code=401)

    # Succès — émettre un token de session aléatoire
    _login_attempts.pop(ip, None)
    session_token = secrets.token_hex(32)
    _sessions[session_token] = now + 7 * 24 * 3600  # expire dans 7 jours

    resp = RedirectResponse(url="/", status_code=302)
    resp.set_cookie(
        _SESSION_COOKIE,
        session_token,
        httponly=True,
        samesite="strict",
        secure=True,
        max_age=60 * 60 * 24 * 7,
    )
    return resp


@app.get("/logout")
async def logout(request: Request):
    token = request.cookies.get(_SESSION_COOKIE, "")
    _sessions.pop(token, None)
    resp = RedirectResponse(url="/login", status_code=302)
    resp.delete_cookie(_SESSION_COOKIE)
    return resp


# ---- Pages ----

@app.get("/")
async def index(request: Request):
    if _AUTH_ENABLED and not _check_auth(request):
        return RedirectResponse(url="/login", status_code=302)
    return FileResponse("static/index.html")


# ---- API ----

@app.get("/api/status")
async def get_status(_: None = Depends(require_auth)):
    orc = app.state.orchestrator
    pending = sum(
        1 for d in orc.bot._pending_drafts.values()
        if d.status == DraftStatus.PENDING
    )
    return {
        "running": orc._running,
        "last_seen_uid": orc.watcher._last_seen_uid,
        "pending_drafts": pending,
    }


@app.get("/api/drafts")
async def get_drafts(_: None = Depends(require_auth)):
    orc = app.state.orchestrator
    drafts = []
    for draft in orc.bot._pending_drafts.values():
        if draft.status == DraftStatus.PENDING:
            drafts.append({
                "id": draft.id,
                "from_name": draft.original_email.from_name,
                "from_addr": draft.original_email.from_addr,
                "subject_original": draft.original_email.subject,
                "subject_reply": draft.subject,
                "body": draft.body,
                "category": draft.category.value,
                "to_addr": draft.to_addr,
                "created_at": draft.created_at,
            })
    return {"drafts": drafts}


@app.post("/api/drafts/{draft_id}/approve")
async def approve_draft(draft_id: str, _: None = Depends(require_auth)):
    orc = app.state.orchestrator
    draft = orc.bot._pending_drafts.get(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft introuvable")
    draft.status = DraftStatus.APPROVED
    del orc.bot._pending_drafts[draft_id]
    await orc._on_draft_approved(draft)
    return {"status": "approved"}


@app.post("/api/drafts/{draft_id}/reject")
async def reject_draft(draft_id: str, _: None = Depends(require_auth)):
    orc = app.state.orchestrator
    draft = orc.bot._pending_drafts.get(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft introuvable")
    del orc.bot._pending_drafts[draft_id]
    await orc._on_draft_rejected(draft)
    return {"status": "rejected"}


class EditRequest(BaseModel):
    instructions: str


@app.post("/api/drafts/{draft_id}/edit")
async def edit_draft(draft_id: str, req: EditRequest, _: None = Depends(require_auth)):
    orc = app.state.orchestrator
    draft = orc.bot._pending_drafts.get(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft introuvable")
    updated = await orc._on_draft_edit(draft, req.instructions)
    orc.bot._pending_drafts[draft_id] = updated
    return {
        "id": updated.id,
        "subject": updated.subject,
        "body": updated.body,
    }


@app.get("/api/history")
async def get_history(_: None = Depends(require_auth)):
    orc = app.state.orchestrator
    if not orc.redis:
        return {"history": []}
    keys = await orc.redis.keys("draft:*")
    history = []
    for key in keys:
        data = await orc.redis.get(key)
        if not data:
            continue
        d = json.loads(data)
        if d.get("status") in ("sent", "rejected", "failed"):
            history.append({
                "id": d["id"],
                "from_name": d["original_email"]["from_name"],
                "from_addr": d["original_email"]["from_addr"],
                "subject": d["original_email"]["subject"],
                "status": d["status"],
                "category": d["category"],
                "created_at": d["created_at"],
                "sent_at": d.get("sent_at"),
            })
    history.sort(key=lambda x: x["created_at"], reverse=True)
    return {"history": history[:30]}
