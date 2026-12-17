"""
Read-only feed (plus "mark done") for the iPhone Home Screen widget.

Deployed on Vercel from the `widget-api` folder of this repo. It reads the same
Neon database as the Streamlit app, using the DATABASE_URL environment variable
that you set in Vercel (never in the code).

The widget never sees a password. Linking works like a TV sign-in code:
  1. The widget makes a random device id and calls GET /api/widget?device=<id>.
  2. While the device is not linked, the reply holds a 6-letter code.
  3. You sign in to the Streamlit tracker with your password and enter that
     code under "Widget". The app writes your user id onto that device.
  4. From then on GET returns that account's open assignments.

GET  /api/widget?device=<id>                                -> {"linked": false, "code": "K7MP2Q"}
                                                               {"linked": true, "account": "...", "items": [...]}
POST /api/widget?device=<id>&action=done&id=<aid>&value=1   -> mark done (value=0 undoes it)
POST /api/widget?device=<id>&action=unlink                  -> forget this device (switch account)
"""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

import psycopg2
import psycopg2.extras

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
CODE_MINUTES = 30
DEVICE_RE = re.compile(r"^[a-z0-9]{24,64}$")
SYSTEM_TITLES = {
    "__SYSTEM_COURSES__", "__SYSTEM_SCHEDULE__", "__SYSTEM_PRIO_CONFIG__",
    "__SYSTEM_MAX_WORK_CONFIG__", "__SYSTEM_COMPLETED_SLOTS__", "__SYSTEM_SEEN_UPDATES__",
    "__SYSTEM_SEEN_RELEASES__", "__SYSTEM_THEME_CONFIG__", "__SYSTEM_SHS_CONFIG__",
}

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS widget_links (
    device_id TEXT PRIMARY KEY,
    pair_code TEXT UNIQUE,
    user_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    linked_at TIMESTAMPTZ,
    last_seen TIMESTAMPTZ
);
"""


def _db():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not set in Vercel")
    url = url.replace("postgresql+psycopg2://", "postgresql://", 1)
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return psycopg2.connect(url, connect_timeout=8)


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def _unpack_notes(raw):
    try:
        data = json.loads(str(raw or ""))
        if isinstance(data, dict):
            return str(data.get("text", "")), str(data.get("prev_status", "Not Started"))
    except Exception:
        pass
    return (str(raw or ""), "Not Started")


def _pair_reply(cur, device: str, row) -> dict:
    """Give an unlinked device a fresh code if it has none or it expired."""
    now = datetime.now(timezone.utc)
    if row and row["pair_code"] and (now - row["created_at"]).total_seconds() < CODE_MINUTES * 60:
        return {"linked": False, "code": row["pair_code"]}
    # Drop old, never-linked devices so codes stay short and unique.
    cur.execute("DELETE FROM widget_links WHERE user_id IS NULL AND created_at < now() - interval '1 day'")
    for _ in range(8):
        code = _new_code()
        try:
            cur.execute("SAVEPOINT pick")
            cur.execute(
                """
                INSERT INTO widget_links (device_id, pair_code, created_at) VALUES (%s, %s, now())
                ON CONFLICT (device_id) DO UPDATE SET pair_code = EXCLUDED.pair_code, created_at = now()
                """,
                (device, code),
            )
            cur.execute("RELEASE SAVEPOINT pick")
            return {"linked": False, "code": code}
        except psycopg2.errors.UniqueViolation:
            cur.execute("ROLLBACK TO SAVEPOINT pick")
    raise RuntimeError("could not make a link code")


def _feed(cur, device: str) -> dict:
    cur.execute("SELECT * FROM widget_links WHERE device_id = %s", (device,))
    row = cur.fetchone()
    if not row or not row["user_id"]:
        return _pair_reply(cur, device, row)

    user_id = row["user_id"]
    cur.execute("UPDATE widget_links SET last_seen = now() WHERE device_id = %s", (device,))
    cur.execute("SELECT email FROM users WHERE id = %s", (user_id,))
    u = cur.fetchone()
    account = (u["email"].split("@")[0] if u and u["email"] else "")
    cur.execute(
        """
        SELECT id, title, course, due_date, status, priority, atype
        FROM assignments
        WHERE user_id = %s AND COALESCE(status, '') <> 'Done' AND COALESCE(course, '') <> 'CONFIG'
        ORDER BY NULLIF(due_date, '') ASC NULLS LAST, priority DESC NULLS LAST
        LIMIT 60
        """,
        (user_id,),
    )
    items = []
    for r in cur.fetchall():
        if str(r["title"] or "") in SYSTEM_TITLES:
            continue
        items.append({
            "id": str(r["id"]),
            "title": str(r["title"] or "Untitled"),
            "course": str(r["course"] or "GENERAL").upper(),
            "due": str(r["due_date"] or "")[:10],
            "status": str(r["status"] or "Not Started"),
            "type": str(r["atype"] or "Homework"),
        })
    return {"linked": True, "account": account, "items": items}


def _done(cur, device: str, aid: str, value: bool) -> dict:
    cur.execute("SELECT user_id FROM widget_links WHERE device_id = %s", (device,))
    row = cur.fetchone()
    if not row or not row["user_id"]:
        return {"ok": False, "error": "not linked"}
    cur.execute("SELECT status, notes FROM assignments WHERE id = %s AND user_id = %s", (aid, row["user_id"]))
    a = cur.fetchone()
    if not a:
        return {"ok": False, "error": "no such assignment"}
    text_part, prev = _unpack_notes(a["notes"])
    current = str(a["status"] or "Not Started")
    if value:
        if current == "Done":
            return {"ok": True}
        new_status, prev = "Done", current
    else:
        new_status = prev if prev and prev != "Done" else "In Progress"
    cur.execute(
        "UPDATE assignments SET status = %s, notes = %s WHERE id = %s AND user_id = %s",
        (new_status, json.dumps({"text": text_part, "prev_status": prev}), aid, row["user_id"]),
    )
    return {"ok": True, "status": new_status}


class handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _run(self, method: str) -> None:
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        device = q.get("device", "")
        if not DEVICE_RE.match(device):
            return self._send(400, {"error": "bad device id"})
        try:
            conn = _db()
            try:
                with conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute(CREATE_SQL)
                    action = q.get("action", "")
                    if method == "GET":
                        body = _feed(cur, device)
                    elif action == "done":
                        body = _done(cur, device, q.get("id", ""), q.get("value", "1") == "1")
                    elif action == "unlink":
                        cur.execute("DELETE FROM widget_links WHERE device_id = %s", (device,))
                        body = {"ok": True}
                    else:
                        body = {"ok": False, "error": "unknown action"}
            finally:
                conn.close()
            self._send(200, body)
        except Exception as e:  # keep the reply short; never echo the database URL
            self._send(500, {"error": type(e).__name__})

    def do_GET(self):
        self._run("GET")

    def do_POST(self):
        self._run("POST")
