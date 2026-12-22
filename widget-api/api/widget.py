"""
Small server for the Home Screen widget. Runs on Vercel from the `widget-api` folder.

It uses the same database as the Streamlit app, through the DATABASE_URL
environment variable set in Vercel (never in the code).

How a phone gets linked, without a password:
  1. A signed-in student gets a script from the tracker. It holds a one-time setup key.
  2. The first time the script runs, it makes a random device key, keeps it in the
     phone's Keychain, and trades the setup key for a link to that account.
  3. The setup key stops working, so a shared script can't open someone's assignments.

Every request sends the device key as "Authorization: Bearer <key>".

GET  /api/widget                                    -> {"linked": true, "account": "...", "items": [...]}
POST /api/widget?action=claim   body {"setup": ..}  -> {"ok": true}
POST /api/widget?action=done    body {"id": ..}     -> {"ok": true}
"""

from __future__ import annotations

import json
import os
import re
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

import psycopg2
import psycopg2.extras

SETUP_MINUTES = 60  # keep in step with WIDGET_SETUP_MINUTES in streamlit_app.py
MAX_BODY_BYTES = 4096
DEVICE_RE = re.compile(r"[a-f0-9]{64}")
SETUP_RE = re.compile(r"[a-f0-9]{32}")


def _db():
    url = os.environ.get("DATABASE_URL", "").strip().strip("\"'")
    if not url:
        raise RuntimeError("DATABASE_URL is not set in Vercel")
    url = re.sub(r"^postgres(ql)?(\+psycopg2)?://", "postgresql://", url)
    return psycopg2.connect(url, connect_timeout=8)


def _linked_user(cur, device: str):
    cur.execute(
        "UPDATE widget_links SET last_seen = now() WHERE device_id = %s AND linked_at IS NOT NULL RETURNING user_id",
        (device,),
    )
    row = cur.fetchone()
    return row["user_id"] if row else None


def _claim(cur, device: str, setup: str) -> dict:
    if not SETUP_RE.fullmatch(setup):
        return {"ok": False, "error": "bad setup key"}
    cur.execute(
        """
        SELECT device_id FROM widget_links
        WHERE pair_code = %s AND linked_at IS NULL AND user_id IS NOT NULL
          AND created_at > now() - make_interval(mins => %s)
        FOR UPDATE
        """,
        (setup, SETUP_MINUTES),
    )
    row = cur.fetchone()
    if not row:
        return {"ok": False, "error": "setup key used or expired"}
    cur.execute("DELETE FROM widget_links WHERE device_id = %s", (device,))
    cur.execute(
        "UPDATE widget_links SET device_id = %s, pair_code = NULL, linked_at = now() WHERE device_id = %s",
        (device, row["device_id"]),
    )
    return {"ok": True}


def _feed(cur, device: str) -> dict:
    user_id = _linked_user(cur, device)
    if not user_id:
        return {"linked": False}
    cur.execute("SELECT email FROM users WHERE id = %s", (user_id,))
    user = cur.fetchone()
    cur.execute(
        """
        SELECT id, title, course, due_date FROM assignments
        WHERE user_id = %s AND COALESCE(status, '') <> 'Done' AND COALESCE(course, '') <> 'CONFIG'
        ORDER BY NULLIF(due_date, '') ASC NULLS LAST, priority DESC NULLS LAST
        LIMIT 100
        """,
        (user_id,),
    )
    items = [
        {
            "id": str(r["id"]),
            "title": str(r["title"] or "Untitled"),
            "course": str(r["course"] or "GENERAL").upper(),
            "due": str(r["due_date"] or "")[:10],
        }
        for r in cur.fetchall()
    ]
    return {"linked": True, "account": user["email"].split("@")[0] if user else "", "items": items}


def _done(cur, device: str, assignment_id: str) -> dict:
    user_id = _linked_user(cur, device)
    if not user_id:
        return {"ok": False, "error": "not linked"}
    cur.execute(
        "SELECT status, notes FROM assignments WHERE id = %s AND user_id = %s AND COALESCE(course, '') <> 'CONFIG' FOR UPDATE",
        (assignment_id, user_id),
    )
    row = cur.fetchone()
    if not row:
        return {"ok": False, "error": "no such assignment"}
    if row["status"] == "Done":
        return {"ok": True}
    # Same notes format as the app, so Completed & Recovery can restore the old status
    notes_text = str(row["notes"] or "")
    try:
        parsed = json.loads(notes_text)
        if isinstance(parsed, dict):
            notes_text = str(parsed.get("text", ""))
    except ValueError:
        pass
    cur.execute(
        "UPDATE assignments SET status = 'Done', notes = %s WHERE id = %s AND user_id = %s",
        (json.dumps({"text": notes_text, "prev_status": row["status"] or "Not Started"}), assignment_id, user_id),
    )
    return {"ok": True}


class handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        try:
            size = min(int(self.headers.get("Content-Length") or 0), MAX_BODY_BYTES)
            data = json.loads(self.rfile.read(size) or b"{}") if size > 0 else {}
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _run(self, method: str) -> None:
        body = self._body() if method == "POST" else {}
        action = parse_qs(urlparse(self.path).query).get("action", [""])[0]
        device = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        if not DEVICE_RE.fullmatch(device):
            # Also what you see when opening the address in a browser
            return self._send(401, {"error": "This address is only for the widget."})
        try:
            conn = _db()
            try:
                with conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    if method == "GET":
                        reply = _feed(cur, device)
                    elif action == "claim":
                        reply = _claim(cur, device, str(body.get("setup") or ""))
                    elif action == "done":
                        reply = _done(cur, device, str(body.get("id") or ""))
                    else:
                        reply = {"ok": False, "error": "unknown action"}
            finally:
                conn.close()
        except Exception as e:
            # Details go to the Vercel log; the reply never includes the database address
            print(f"widget error: {type(e).__name__}")
            return self._send(500, {"error": "server error"})
        self._send(200, reply)

    def do_GET(self):
        self._run("GET")

    def do_POST(self):
        self._run("POST")
