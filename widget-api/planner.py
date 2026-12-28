"""The study planner, shared by the tracker (streamlit_app.py) and the phone version (api/widget.py).

Plain Python with no Streamlit or pandas, so both show the same plan.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Union

PRIORITY_OPTIONS = ["Low", "Medium", "High"]
DAYS_OF_WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _is_missing(value: Any) -> bool:
    """None, and the empty values pandas uses (which are never equal to themselves)."""
    try:
        return value is None or bool(value != value)
    except (TypeError, ValueError):
        return True


def priority_to_label(val: Any) -> str:
    if _is_missing(val) or val is None:
        return "Medium"
    if isinstance(val, (int, float)):
        v = int(val)
        return "Low" if v <= 3 else ("Medium" if v <= 7 else "High")
    s = str(val).strip().title()
    if s in PRIORITY_OPTIONS:
        return s
    return priority_to_label(int(s)) if s.isdigit() else "Medium"


def priority_to_int(label_or_val: Any) -> int:
    if isinstance(label_or_val, (int, float)):
        return max(1, min(10, int(label_or_val)))
    return {"Low": 2, "Medium": 5, "High": 9}.get(str(label_or_val).strip().title(), 5)


def parse_eta_to_mins(eta_raw: Any) -> int:
    if not eta_raw or _is_missing(eta_raw):
        return 30
    s = str(eta_raw).lower().strip()
    # For a range such as "30-45 mins", plan with the first number.
    s = re.sub(r"(\d*\.?\d+)\s*(?:-|–|to)\s*\d*\.?\d+", r"\1", s)
    hours = re.search(r"(\d*\.?\d+)\s*-?\s*(?:hours?|hrs?|h)(?![a-z])", s)
    minutes = re.search(r"(\d+)\s*-?\s*(?:minutes?|mins?|m)(?![a-z])", s)
    if hours:
        return max(15, round(float(hours.group(1)) * 60) + (int(minutes.group(1)) if minutes else 0))
    first_num = minutes or re.search(r"(\d+)", s)
    return max(10, int(first_num.group(1))) if first_num else 30


def is_study_task(atype: str, title: str, notes: str) -> bool:
    content = f"{atype} {title} {notes}".lower()
    return any(kw in content for kw in ["study", "studying", "review", "prep", "prepping", "practice", "flashcard", "quiz", "test", "exam"])


def is_daily_recurring_task(eta_raw: Any, title: str, notes: str) -> bool:
    content = f"{str(eta_raw)} {title} {notes}".lower()
    return any(kw in content for kw in ["/day", "per day", "a day", "daily", "every day", "each day", "per-day", "/ d"])


def format_study_display_title(raw_title: str) -> str:
    t_lower = raw_title.lower()
    return raw_title if any(w in t_lower for w in ["study", "review", "prep", "practice", "flashcard"]) else f"Study for {raw_title}"


def parse_date_iso_or_empty(s: Any) -> Optional[date]:
    if s is None or _is_missing(s):
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            pass
    return None


def parse_time_str(t_str: str) -> Optional[time]:
    if not t_str or _is_missing(t_str):
        return None
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(str(t_str).strip().upper(), fmt).time()
        except ValueError:
            pass
    return None


def next_busy_date(item: Dict[str, Any], today: date) -> Optional[date]:
    """The next day this weekly busy time happens, counting today."""
    if item.get("day") not in DAYS_OF_WEEK:
        return None
    return today + timedelta(days=(DAYS_OF_WEEK.index(item["day"]) - today.weekday()) % 7)


def get_busy_off(item: Dict[str, Any], field: str, today: date) -> Optional[Dict[str, str]]:
    """How this busy time is switched off, or None when it's on. An off period ends by itself once its date has passed.

    field is "off" for one busy time, or "paused" for the switch that covers all of them.
    Modes: "always", "until" (counts again on the date), "day" (off on that date only).
    """
    saved = item.get(field)
    if field == "off" and not saved and item.get("skip_date"):  # Saved by the first version of this menu
        saved = {"mode": "day", "date": item["skip_date"]}
    if not saved:
        return None
    if not isinstance(saved, dict) or saved.get("mode") not in ("until", "day"):
        return {"mode": "always"}
    try:
        end = date.fromisoformat(str(saved.get("date")))
    except ValueError:
        return None
    still_off = end > today if saved["mode"] == "until" else end >= today
    return {"mode": saved["mode"], "date": end.isoformat()} if still_off else None


def is_busy_active(item: Dict[str, Any], on_date: date, today: date) -> bool:
    """Whether the plan for on_date should work around this busy time."""
    for field in ("off", "paused"):
        off = get_busy_off(item, field, today)
        if off and (
            off["mode"] == "always"
            or (off["mode"] == "until" and on_date.isoformat() < off["date"])
            or (off["mode"] == "day" and on_date.isoformat() == off["date"])
        ):
            return False
    return True


def generate_ai_study_plan(
    tasks: List[Dict[str, Any]],
    schedule: List[Dict[str, Any]],
    max_daily_mins_config: Union[Dict[str, int], int],
    now_local: datetime,
) -> Dict[str, Any]:
    """Places unfinished work into the free time of the next seven days, around busy times and daily limits."""
    if not tasks:
        return {"status": "no_tasks", "plan": {}}
    incomplete = [t for t in tasks if t.get("status") != "Done"]
    if not incomplete:
        return {"status": "all_done", "plan": {}}

    today = now_local.date()
    now_mins = now_local.hour * 60 + now_local.minute
    if now_mins % 5 != 0:
        now_mins += (5 - (now_mins % 5))

    task_queue = []
    for row in incomplete:
        known_due = parse_date_iso_or_empty(row.get("due_date"))
        due_d = known_due or (today + timedelta(days=7))
        days_until = max(0, (due_d - today).days)
        prio_val = priority_to_int(row.get("priority"))
        eta_raw = str(row.get("eta") or "")
        atype = str(row.get("atype") or "Homework")
        title = str(row.get("title") or "Untitled")
        notes = str(row.get("notes") or "")
        is_study = is_study_task(atype, title, notes)
        task_queue.append({
            "id": row.get("id"),
            "title": format_study_display_title(title) if is_study else title,
            "course": row.get("course") or "GENERAL",
            "priority": priority_to_label(prio_val),
            "score": prio_val * (10.0 / max(1, days_until)),
            "eta_mins": parse_eta_to_mins(eta_raw),
            "days_until": days_until,
            "has_due": known_due is not None,
            # Studying daily only makes sense when there's a test date to work toward
            "repeat_daily": known_due is not None and (is_study or is_daily_recurring_task(eta_raw, title, notes)),
        })

    # Work with a due date gets the time first; undated work uses what's left
    # Ties go by name, so the site and the phone version always agree
    task_queue.sort(key=lambda x: (str(x["title"]).lower(), str(x["id"])))
    task_queue.sort(key=lambda x: (x["has_due"], x["score"]), reverse=True)
    plan = {DAYS_OF_WEEK[(today.weekday() + i) % 7]: {"busy": [], "slots": []} for i in range(7)}

    for i in range(7):
        day_date = today + timedelta(days=i)
        day_name = DAYS_OF_WEEK[day_date.weekday()]
        max_daily_mins = max_daily_mins_config.get(day_name, 60) if isinstance(max_daily_mins_config, dict) else int(max_daily_mins_config)
        default_start = (10 * 60) if day_date.weekday() in (5, 6) else (15 * 60 + 30)
        day_end = (20 * 60) if day_date.weekday() in (5, 6) else (21 * 60)
        day_start = max(default_start, now_mins) if i == 0 else default_start

        busy_intervals = []
        for ev in [s for s in schedule if s.get("day") == day_name and is_busy_active(s, day_date, today)]:
            st_t, end_t = parse_time_str(ev.get("start")), parse_time_str(ev.get("end"))
            if st_t and end_t:
                busy_intervals.append((st_t.hour * 60 + st_t.minute, end_t.hour * 60 + end_t.minute))
                plan[day_name]["busy"].append(f"{ev.get('title')} ({ev.get('start')} - {ev.get('end')})")
        busy_intervals.sort(key=lambda x: x[0])

        free_slots, curr = [], day_start
        for b_s, b_e in busy_intervals:
            if b_s > curr and min(b_s, day_end) > curr:
                free_slots.append([curr, min(b_s, day_end)])
            curr = max(curr, b_e)
        if curr < day_end:
            free_slots.append([curr, day_end])

        day_sched_mins, remaining = 0, []
        for t in task_queue:
            target_max_day = max(0, t["days_until"] - 1) if t["days_until"] > 0 else 0
            if i <= target_max_day and day_sched_mins < max_daily_mins:
                scheduled, needed = False, t["eta_mins"]
                for slot in free_slots:
                    if (slot[1] - slot[0]) >= needed:
                        st_m, end_m = slot[0], slot[0] + needed
                        plan[day_name]["slots"].append({
                            "slot_key": f"daily_{t['id']}_{day_date.isoformat()}",
                            "task_id": t["id"], "day_name": day_name, "day_date_str": day_date.isoformat(),
                            "time": f"{time(st_m // 60, st_m % 60).strftime('%I:%M %p').lstrip('0')} - {time(end_m // 60, end_m % 60).strftime('%I:%M %p').lstrip('0')}",
                            "title": t["title"], "course": t["course"], "priority": t["priority"], "eta_mins": needed,
                        })
                        slot[0] = end_m
                        day_sched_mins += needed
                        scheduled = True
                        break
                if not scheduled or t["repeat_daily"]:
                    remaining.append(t)
            else:
                remaining.append(t)
        task_queue = remaining

    return {"status": "success", "plan": plan}


def change_completed_slot(raw: Any, today: str, slot_key: str, slot: Optional[Dict[str, Any]]) -> str:
    """The saved check-offs with one added, or taken out when slot is None. Only today's are kept."""
    try:
        saved = json.loads(raw or "{}")
    except (TypeError, ValueError):
        saved = {}
    slots = saved.get(today) if isinstance(saved, dict) else None
    slots = {k: v for k, v in slots.items() if k != slot_key} if isinstance(slots, dict) else {}
    if slot is not None:
        slots[slot_key] = slot
    return json.dumps({today: slots})
