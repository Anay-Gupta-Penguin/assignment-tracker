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

GET  /api/widget                                    -> {"linked": true, "account": "...", "items": [...], "schedule": [...]}
POST /api/widget?action=claim   body {"setup": ..}  -> {"ok": true}
POST /api/widget?action=done    body {"id": ..}     -> {"ok": true}

The phone version (public/companion) links the same way. When it's set to Admin Only in Releases, these only answer the admin:

GET  /api/widget?action=companion                         -> everything the companion shows
POST /api/widget?action=status  body {"id": .., "status": ..} -> {"ok": true}
POST /api/widget?action=add     body {"id": .., "title": .., "course": .., "due": .., "type": .., "priority": ..} -> {"ok": true}
POST /api/widget?action=event   body {"id": .., "title": .., "date": .., "end_date": .., "start": .., "end": .., "notes": ..} -> {"ok": true}
POST /api/widget?action=event_delete  body {"id": ..}          -> {"ok": true}
POST /api/widget?action=slot    body {"key": .., "done": true or false, "time": ..} -> {"ok": true}   (one part of the study plan)
POST /api/widget?action=unlink  body {}                        -> {"ok": true}
"""

from __future__ import annotations

import json
import os
import re
import uuid
import sys
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

from zoneinfo import ZoneInfo

import psycopg2
import psycopg2.extras

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import planner  # noqa: E402  (these two are in the folder above this one)
import shs_schedule  # noqa: E402

SETUP_MINUTES = 60  # keep in step with WIDGET_SETUP_MINUTES in streamlit_app.py
MAX_BODY_BYTES = 4096
DEVICE_RE = re.compile(r"[a-f0-9]{64}")
SHEET_CACHE_SECONDS = 300
ADMIN_EMAILS = {"30guptaa@simsburyschools.net"}  # keep in step with streamlit_app.py
STATUSES = ("Not Started", "In Progress", "Done")
TYPES = ("Homework", "Essay", "Presentation", "Test & Quizzes", "Other")
UUID_RE = re.compile(r"[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}")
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


_sheet_cache: dict = {}  # sheet address -> (time fetched, days)


def _sheet_days(url: str) -> dict:
    """School days from the Google Sheet, kept for a few minutes. Falls back to the last good copy."""
    # Students can set this address themselves, so only ever contact Google Sheets
    if not re.match(r"https://docs\.google\.com/spreadsheets/", url):
        return {}
    fetched, days = _sheet_cache.get(url, (0, {}))
    if time.time() - fetched > SHEET_CACHE_SECONDS:
        fresh = shs_schedule.fetch_sheet_map(url)
        days = days if "__ERROR__" in fresh else fresh
        _sheet_cache[url] = (time.time(), days)
    return days


def _minutes(clock: str) -> int:
    t = datetime.strptime(clock, "%I:%M %p")
    return t.hour * 60 + t.minute


def _schedule(raw_config: str, default_sheet: str) -> list:
    """Today plus the next two school days, so the widget still works after a day offline."""
    try:
        cfg = json.loads(raw_config or "{}")
    except ValueError:
        cfg = {}
    cfg = cfg if isinstance(cfg, dict) else {}
    lunches = cfg.get("lunches") or {letter: cfg.get("lunch", "L2") for letter in "ABCDX"}
    sheet = _sheet_days(str(cfg.get("sheet_url") or default_sheet or "").strip())

    today = datetime.now(ZoneInfo("America/New_York")).date()
    days, upcoming = [], 0
    for offset in range(21):
        day = today + timedelta(days=offset)
        info = shs_schedule.get_day_info(day, sheet)
        in_school = info["letter"] not in ("NO SCHOOL", "WEEKEND")
        if offset and not in_school:
            continue
        blocks = shs_schedule.build_bell_blocks(
            info["letter"], info["schedule"], lunches.get(info["letter"], "L2"), cfg.get("periods") or {}, cfg.get("study_rooms") or {}
        ) if in_school else []
        days.append({
            "date": day.isoformat(),
            "letter": info["letter"],
            "type": info["schedule"],
            "note": info.get("note") or "",
            "blocks": [
                {"name": b["class_name"], "start": _minutes(b["start"]), "end": _minutes(b["end"]), "lunch": b["is_lunch"] == "1", "room": b["room"]}
                for b in blocks
            ],
        })
        upcoming += 1 if offset else 0
        if upcoming == 2:
            break
    return days


def _schedule_settings(cur, user_id: str):
    """What _schedule needs from the database, or None when the bell schedule is turned off."""
    cur.execute("SELECT to_regclass('app_settings') IS NOT NULL AS ready")
    default_sheet = ""
    if cur.fetchone()["ready"]:
        cur.execute("SELECT value FROM app_settings WHERE key = 'shs_calendar_url'")
        row = cur.fetchone()
        default_sheet = row["value"] if row else ""
    cur.execute("SELECT status FROM feature_flags WHERE feature_key = 'shs_bell_schedule'")
    flag = cur.fetchone()
    if flag and flag["status"] == "admin_only":
        return None
    cur.execute("SELECT notes FROM assignments WHERE user_id = %s AND title = '__SYSTEM_SHS_CONFIG__' LIMIT 1", (user_id,))
    row = cur.fetchone()
    return (row["notes"] if row else "", default_sheet)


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
    return {
        "linked": True,
        "account": user["email"].split("@")[0] if user else "",
        "items": items,
        "schedule_settings": _schedule_settings(cur, user_id),
    }


def _done(cur, device: str, assignment_id: str) -> dict:
    user_id = _linked_user(cur, device)
    if not user_id:
        return {"ok": False, "error": "not linked"}
    return _set_status(cur, user_id, assignment_id, "Done")


def _read_notes(raw) -> tuple:
    """The notes text and the status from before it was finished."""
    try:
        parsed = json.loads(str(raw or ""))
        if isinstance(parsed, dict):
            return str(parsed.get("text", "")), str(parsed.get("prev_status") or "")
    except ValueError:
        pass
    return str(raw or ""), ""


def _set_status(cur, user_id: str, assignment_id: str, status: str) -> dict:
    cur.execute(
        "SELECT status, notes FROM assignments WHERE id = %s AND user_id = %s AND COALESCE(course, '') <> 'CONFIG' FOR UPDATE",
        (assignment_id, user_id),
    )
    row = cur.fetchone()
    if not row:
        return {"ok": False, "error": "no such assignment"}
    if row["status"] == status:
        return {"ok": True}
    # Same notes format as the app, so Completed & Recovery can restore the old status
    prev_status = (row["status"] or "Not Started") if status == "Done" else status
    cur.execute(
        "UPDATE assignments SET status = %s, notes = %s WHERE id = %s AND user_id = %s",
        (status, json.dumps({"text": _read_notes(row["notes"])[0], "prev_status": prev_status}), assignment_id, user_id),
    )
    return {"ok": True}


def _companion_user(cur, device: str):
    """(user, None) when the phone version is on for them, or (None, why not)."""
    user_id = _linked_user(cur, device)
    if not user_id:
        return None, "not linked"
    cur.execute("SELECT id, email FROM users WHERE id = %s", (user_id,))
    user = cur.fetchone()
    if not user:
        return None, "not linked"
    cur.execute("SELECT status FROM feature_flags WHERE feature_key = 'phone_version'")
    flag = cur.fetchone()
    if flag and flag["status"] == "admin_only" and str(user["email"]).strip().lower() not in ADMIN_EMAILS:
        return None, "turned off"
    return user, None


def _saved_list(raw) -> list:
    try:
        parsed = json.loads(raw or "[]")
    except ValueError:
        return []
    return parsed if isinstance(parsed, list) else []


def _theme(raw) -> dict:
    """The parts of the student's theme that the phone version copies. Photo backgrounds stay on the site."""
    try:
        cfg = json.loads(raw or "{}")
    except ValueError:
        cfg = {}
    if not isinstance(cfg, dict):
        return {}
    return {k: str(cfg[k])[:60] for k in ("preset", "mode", "accent", "bg_type", "solid_bg", "grad_1", "grad_2") if cfg.get(k)}


def _iso_day(value) -> str:
    try:
        return datetime.strptime(str(value or "")[:10], "%Y-%m-%d").date().isoformat()
    except ValueError:
        return ""


def _companion(cur, device: str) -> dict:
    user, problem = _companion_user(cur, device)
    if problem:
        return {"linked": False, "error": problem}
    user_id = user["id"]
    cur.execute(
        """
        SELECT id, title, course, due_date, status, priority, atype, eta, notes FROM assignments
        WHERE user_id = %s AND COALESCE(status, '') <> 'Done' AND COALESCE(course, '') <> 'CONFIG'
        ORDER BY NULLIF(due_date, '') ASC NULLS LAST LIMIT 300
        """,
        (user_id,),
    )
    items = [
        {
            "id": str(r["id"]), "title": str(r["title"] or "Untitled"), "course": str(r["course"] or "GENERAL").upper(),
            "due": _iso_day(r["due_date"]), "status": str(r["status"] or "Not Started"), "priority": _priority(r["priority"]),
            "type": str(r["atype"] or "Homework"), "eta": str(r["eta"] or ""), "notes": _read_notes(r["notes"])[0],
        }
        for r in cur.fetchall()
    ]
    cur.execute(
        "SELECT title, notes FROM assignments WHERE user_id = %s AND title IN ('__SYSTEM_EVENTS__', '__SYSTEM_COURSES__', '__SYSTEM_THEME_CONFIG__', "
        "'__SYSTEM_SCHEDULE__', '__SYSTEM_MAX_WORK_CONFIG__', '__SYSTEM_COMPLETED_SLOTS__')",
        (user_id,),
    )
    raw = {r["title"]: r["notes"] for r in cur.fetchall()}
    saved = {title: _saved_list(raw.get(title)) for title in ("__SYSTEM_EVENTS__", "__SYSTEM_COURSES__")}
    return {
        "linked": True,
        "account": user["email"].split("@")[0],
        "items": items,
        "events": sorted(
            (
                {**{k: str(ev.get(k) or "") for k in ("id", "title", "start", "end", "notes")}, "date": _iso_day(ev.get("date")), "end_date": _iso_day(ev.get("end_date"))}
                for ev in saved.get("__SYSTEM_EVENTS__", []) if isinstance(ev, dict) and _iso_day(ev.get("date"))
            ),
            key=lambda ev: _start_minutes(ev["start"]),
        ),
        "plan": _plan(cur, user, items, raw),
        "theme": _theme(raw.get("__SYSTEM_THEME_CONFIG__")),
        "courses": [str(c) for c in saved.get("__SYSTEM_COURSES__", [])],
        "schedule": [],
        "schedule_settings": _schedule_settings(cur, user_id),
        "laptop_mouse": str(user["email"]).strip().lower() in ADMIN_EMAILS,  # see moto-mouse/README.md
    }


def _saved_dict(raw) -> dict:
    try:
        parsed = json.loads(raw or "{}")
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _plan(cur, user: dict, items: list, raw: dict):
    """The same seven days as the tracker's Planner tab, or None when the planner is off for this student."""
    cur.execute("SELECT status FROM feature_flags WHERE feature_key = 'ai_study_planner'")
    flag = cur.fetchone()
    if flag and flag["status"] == "admin_only" and str(user["email"]).strip().lower() not in ADMIN_EMAILS:
        return None
    now = datetime.now(ZoneInfo("America/New_York"))
    tasks = [
        {"id": t["id"], "title": t["title"], "course": t["course"], "due_date": t["due"], "status": t["status"], "priority": t["priority"], "atype": t["type"], "eta": t["eta"], "notes": t["notes"]}
        for t in items
    ]
    saved_limits = _saved_dict(raw.get("__SYSTEM_MAX_WORK_CONFIG__"))
    limits = {d: saved_limits[d] if isinstance(saved_limits.get(d), int) else 60 for d in planner.DAYS_OF_WEEK}
    busy = [b for b in _saved_list(raw.get("__SYSTEM_SCHEDULE__")) if isinstance(b, dict)]
    plan = planner.generate_ai_study_plan(tasks, busy, limits, now)["plan"]
    done = _saved_dict(raw.get("__SYSTEM_COMPLETED_SLOTS__")).get(now.date().isoformat())
    done = done if isinstance(done, dict) else {}
    placed = {s["task_id"] for d in plan.values() for s in d["slots"]} | {s.get("task_id") for s in done.values() if isinstance(s, dict)}
    days = []
    for offset in range(7):
        day = now.date() + timedelta(days=offset)
        info = plan.get(planner.DAYS_OF_WEEK[day.weekday()], {"busy": [], "slots": []})
        days.append({
            "date": day.isoformat(),
            "busy": info["busy"],
            "slots": [{"key": s["slot_key"], "task": s["task_id"], "title": s["title"], "course": s["course"], "time": s["time"], "minutes": s["eta_mins"]} for s in info["slots"]],
        })
    return {"days": days, "done": list(done), "unplaced": [t["title"] for t in items if t["id"] not in placed]}


SLOT_RE = re.compile(r"daily_(.{1,80})_(\d{4}-\d{2}-\d{2})")


def _slot(cur, device: str, body: dict) -> dict:
    """Checks off one part of the plan for today, the way the tracker does, or puts it back."""
    user, problem = _companion_user(cur, device)
    if problem:
        return {"ok": False, "error": problem}
    user_id, key = user["id"], str(body.get("key") or "")
    match = SLOT_RE.fullmatch(key)
    if not match or not _iso_day(match[2]):
        return {"ok": False, "error": "bad slot"}
    slot = None
    if body.get("done"):
        cur.execute("SELECT * FROM assignments WHERE id = %s AND user_id = %s AND COALESCE(course, '') <> 'CONFIG'", (match[1], user_id))
        task = cur.fetchone()
        if not task:
            return {"ok": False, "error": "no such assignment"}
        title, kind = str(task["title"] or "Untitled"), str(task["atype"] or "Homework")
        study = planner.is_study_task(kind, title, _read_notes(task["notes"])[0])
        day = datetime.strptime(match[2], "%Y-%m-%d")
        when = str(body.get("time") or "")
        slot = {
            "slot_key": key, "task_id": match[1], "day_name": planner.DAYS_OF_WEEK[day.weekday()], "day_date_str": match[2],
            "time": when if re.fullmatch(r"\d{1,2}:\d{2} [AP]M - \d{1,2}:\d{2} [AP]M", when) else "",
            "title": planner.format_study_display_title(title) if study else title, "course": str(task["course"] or "GENERAL").upper(),
            "priority": planner.priority_to_label(_priority(task["priority"])), "eta_mins": planner.parse_eta_to_mins(task["eta"]),
        }
    now = datetime.now(ZoneInfo("America/New_York"))
    row_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"user_completed_slots_config_{user_id}"))  # same id as _cfg_uuid in streamlit_app.py
    cur.execute(
        """
        INSERT INTO assignments (id, user_id, title, course, due_date, status, priority, atype, eta, notes, created_at)
        VALUES (%s, %s, '__SYSTEM_COMPLETED_SLOTS__', 'CONFIG', '', 'Not Started', 0, 'Other', '', '{}', %s) ON CONFLICT (id) DO NOTHING
        """,
        (row_id, user_id, now.isoformat()),
    )
    # Holds the row, so a check-off made in the tracker at the same moment isn't lost
    cur.execute("SELECT notes FROM assignments WHERE id = %s FOR UPDATE", (row_id,))
    changed = planner.change_completed_slot(cur.fetchone()["notes"], now.date().isoformat(), key, slot)
    cur.execute("UPDATE assignments SET notes = %s WHERE id = %s", (changed, row_id))
    return {"ok": True}


def _priority(value) -> int:
    try:
        return max(1, min(10, int(value)))
    except (TypeError, ValueError):
        return {"low": 2, "high": 9}.get(str(value or "").strip().lower(), 5)


def _start_minutes(clock: str) -> int:
    try:
        return _minutes(clock)
    except ValueError:
        return -1  # all day comes first


def _add(cur, device: str, body: dict) -> dict:
    user, problem = _companion_user(cur, device)
    if problem:
        return {"ok": False, "error": problem}
    user_id = user["id"]
    title, new_id = str(body.get("title") or "").strip()[:200], str(body.get("id") or "")
    if not title or title.startswith("__SYSTEM") or not UUID_RE.fullmatch(new_id):
        return {"ok": False, "error": "bad assignment"}
    course = str(body.get("course") or "").strip().upper()[:60]
    # The phone picks the id, so sending the same one again after a lost connection can't add it twice
    cur.execute(
        """
        INSERT INTO assignments (id, user_id, title, course, due_date, status, priority, atype, eta, notes, created_at)
        VALUES (%s, %s, %s, %s, %s, 'Not Started', %s, %s, '', %s, %s) ON CONFLICT (id) DO NOTHING
        """,
        (
            new_id, user_id, title, course if course not in ("", "CONFIG") else "GENERAL", _iso_day(body.get("due")), _priority(body.get("priority")),
            body.get("type") if body.get("type") in TYPES else "Homework", json.dumps({"text": "", "prev_status": "Not Started"}),
            datetime.now(ZoneInfo("America/New_York")).isoformat(),
        ),
    )
    return {"ok": True}


def _clock(value) -> str:
    """A time the way the tracker saves it, like "6:30 PM", or "" when it isn't one."""
    try:
        return datetime.strptime(str(value or "").strip().upper(), "%I:%M %p").strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return ""


def _change_event(cur, device: str, body: dict, delete: bool) -> dict:
    """Adds, edits, or deletes one calendar event, leaving the rest of the list as it is."""
    user, problem = _companion_user(cur, device)
    if problem:
        return {"ok": False, "error": problem}
    user_id, event_id = user["id"], str(body.get("id") or "")
    event = None
    if not UUID_RE.fullmatch(event_id):
        return {"ok": False, "error": "bad event"}
    if not delete:
        date, end_date = _iso_day(body.get("date")), _iso_day(body.get("end_date"))
        event = {
            "id": event_id, "title": str(body.get("title") or "").strip()[:100], "date": date, "end_date": end_date if end_date > date else "",
            "start": _clock(body.get("start")), "end": _clock(body.get("end")), "notes": str(body.get("notes") or "").strip()[:1000],
        }
        if not event["title"] or not date:
            return {"ok": False, "error": "bad event"}
    row_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"user_events_config_{user_id}"))  # same id as _cfg_uuid in streamlit_app.py
    cur.execute(
        """
        INSERT INTO assignments (id, user_id, title, course, due_date, status, priority, atype, eta, notes, created_at)
        VALUES (%s, %s, '__SYSTEM_EVENTS__', 'CONFIG', '', 'Not Started', 0, 'Other', '', '[]', %s) ON CONFLICT (id) DO NOTHING
        """,
        (row_id, user_id, datetime.now(ZoneInfo("America/New_York")).isoformat()),
    )
    # Holds the row, so a change made in the tracker at the same moment isn't lost
    cur.execute("SELECT notes FROM assignments WHERE id = %s FOR UPDATE", (row_id,))
    events = [ev for ev in _saved_list(cur.fetchone()["notes"]) if isinstance(ev, dict)]
    known = any(ev.get("id") == event_id for ev in events)
    if event and not known and len(events) >= 1000:
        return {"ok": False, "error": "too many events"}
    if not event:
        events = [ev for ev in events if ev.get("id") != event_id]
    else:
        events = [event if ev.get("id") == event_id else ev for ev in events] if known else events + [event]
    cur.execute("UPDATE assignments SET notes = %s WHERE id = %s", (json.dumps(events), row_id))
    return {"ok": True}


def _status(cur, device: str, body: dict) -> dict:
    user, problem = _companion_user(cur, device)
    if problem:
        return {"ok": False, "error": problem}
    user_id = user["id"]
    if body.get("status") not in STATUSES:
        return {"ok": False, "error": "bad status"}
    return _set_status(cur, user_id, str(body.get("id") or ""), body["status"])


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
                    if method == "GET" and action == "companion":
                        reply = _companion(cur, device)
                    elif method == "GET":
                        reply = _feed(cur, device)
                    elif action == "claim":
                        reply = _claim(cur, device, str(body.get("setup") or ""))
                    elif action == "done":
                        reply = _done(cur, device, str(body.get("id") or ""))
                    elif action == "status":
                        reply = _status(cur, device, body)
                    elif action == "slot":
                        reply = _slot(cur, device, body)
                    elif action in ("event", "event_delete"):
                        reply = _change_event(cur, device, body, delete=action == "event_delete")
                    elif action == "unlink":
                        cur.execute("DELETE FROM widget_links WHERE device_id = %s AND linked_at IS NOT NULL", (device,))
                        reply = {"ok": True}
                    elif action == "add":
                        reply = _add(cur, device, body)
                    else:
                        reply = {"ok": False, "error": "unknown action"}
            finally:
                conn.close()
            settings = reply.pop("schedule_settings", None)
            if settings:
                # Runs after the database is closed, and never stops the assignments from loading
                try:
                    reply["schedule"] = _schedule(*settings)
                except Exception as e:
                    print(f"schedule error: {type(e).__name__}")
        except Exception as e:
            # Details go to the Vercel log; the reply never includes the database address
            print(f"widget error: {type(e).__name__}")
            return self._send(500, {"error": "server error"})
        self._send(200, reply)

    def do_GET(self):
        self._run("GET")

    def do_POST(self):
        self._run("POST")
