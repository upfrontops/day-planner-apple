#!/usr/bin/env python3
"""
Calendar Dashboard -- minimal Flask app.
Full-screen countdown timer with DO/DON'T guardrails from calendar events.

Run:  python3 app.py
Port: 8420

Requires: pip install flask
"""

import sys
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template

# Find gcal_ops -- check skill symlink first, then relative path
for gcal_path in [
    os.path.expanduser("~/.claude/skills/gcal-api/scripts"),
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "gcal-api", "scripts"),
]:
    if os.path.exists(os.path.join(gcal_path, "gcal_ops.py")):
        sys.path.insert(0, gcal_path)
        break

from gcal_ops import get_service, now_local, list_events, _extract_event_data

LOCAL_TZ = ZoneInfo("America/New_York")
app = Flask(__name__)

# Cache the calendar connection
_cal_service = None


def _get_service():
    global _cal_service
    if _cal_service is None:
        _cal_service = get_service()
    return _cal_service


def _parse_do_dont(description):
    """Extract DO/DON'T sections and DONE WHEN from event description."""
    if not description:
        return None, None, None, None

    lines = description.split("\n")
    do_items = []
    dont_items = []
    checklist = []
    done_when = None

    section = None
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped == "[planner-created]":
            continue

        clean = re.sub(r'^[\U0001f300-\U0001fAFF\u2600-\u27BF\u2700-\u27BF\u26A0\uFE0F\u2705\U0001f6ab\u26a0\U0001f4cb]+\s*', '', stripped)
        clean_upper = clean.upper()

        if clean_upper.startswith("DON'T") or clean_upper.startswith("DONT") or clean_upper.startswith("DON\u2019T"):
            section = "dont"
            continue
        if clean_upper.startswith("DO:") or clean_upper == "DO":
            section = "do"
            continue
        if clean_upper.startswith("DISTRACTION TRAP"):
            section = "dont"
            continue
        if clean_upper.startswith("LINKS") or clean_upper.startswith("LINK:"):
            section = None
            continue
        if clean_upper.startswith("DONE WHEN"):
            done_when = clean.split(":", 1)[1].strip() if ":" in clean else clean
            section = None
            continue
        if clean_upper.startswith("MILESTONES"):
            section = None
            continue

        if stripped.startswith("\u2610"):
            checklist.append(stripped)
            continue

        if section == "do" and (stripped.startswith("-") or stripped.startswith("\u2022")):
            do_items.append(stripped[1:].strip())
        elif section == "dont" and (stripped.startswith("-") or stripped.startswith("\u2022")):
            dont_items.append(stripped[1:].strip())

    return (
        do_items if do_items else None,
        dont_items if dont_items else None,
        done_when,
        checklist if checklist else None,
    )


def _caldav_events_in_range(start_dt, end_dt):
    """Fetch events from CalDAV in a time range, return as extracted dicts."""
    cal = _get_service()
    try:
        results = cal.date_search(start=start_dt, end=end_dt, expand=True)
    except Exception as e:
        print(f"Calendar API error: {e}")
        return []

    events = []
    for ev in results:
        data = _extract_event_data(ev)
        if data:
            events.append(data)

    # Sort by start time
    def sort_key(e):
        dt = e.get("_start_dt")
        if dt is None:
            return datetime.max.replace(tzinfo=LOCAL_TZ)
        if not isinstance(dt, datetime):
            return datetime.combine(dt, datetime.min.time()).replace(tzinfo=LOCAL_TZ)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=LOCAL_TZ)
        return dt

    events.sort(key=sort_key)
    return events


def _get_current_and_upcoming():
    """Get current event (with description) and next 3 upcoming events."""
    now = now_local()
    time_min = now - timedelta(hours=1)
    time_max = now + timedelta(hours=12)

    events = _caldav_events_in_range(time_min, time_max)

    current = None
    upcoming = []

    for ev in events:
        start_dt = ev.get("_start_dt")
        end_dt = ev.get("_end_dt")

        if not start_dt or not end_dt:
            continue
        if not isinstance(start_dt, datetime) or not isinstance(end_dt, datetime):
            continue

        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=LOCAL_TZ)
        if end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=LOCAL_TZ)

        if start_dt <= now < end_dt:
            remaining = end_dt - now
            secs_left = int(remaining.total_seconds())
            mins_left = secs_left // 60
            total_secs = int((end_dt - start_dt).total_seconds())
            total_mins = total_secs // 60
            elapsed_secs = total_secs - secs_left
            pct = round((elapsed_secs / total_secs) * 100) if total_secs > 0 else 0

            do_items, dont_items, done_when, checklist = _parse_do_dont(ev.get("description", ""))

            current = {
                "summary": ev.get("summary", "(no title)"),
                "seconds_left": secs_left,
                "minutes_left": mins_left,
                "total_minutes": total_mins,
                "percent_complete": pct,
                "end_time": end_dt.strftime("%-I:%M %p"),
                "start_time": start_dt.strftime("%-I:%M %p"),
                "color_id": ev.get("colorId"),
                "do": do_items,
                "dont": dont_items,
                "done_when": done_when,
                "description": ev.get("description", ""),
                "checklist": checklist,
            }
        elif start_dt > now and len(upcoming) < 3:
            upcoming.append({
                "summary": ev.get("summary", "(no title)"),
                "seconds_until": int((start_dt - now).total_seconds()),
                "minutes_until": int((start_dt - now).total_seconds() / 60),
                "start_time": start_dt.strftime("%-I:%M %p"),
                "end_time": end_dt.strftime("%-I:%M %p"),
                "color_id": ev.get("colorId"),
            })

        if current and len(upcoming) >= 3:
            break

    return current, upcoming


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/current")
def api_current():
    try:
        current, upcoming = _get_current_and_upcoming()
        now = now_local()
        return jsonify({
            "ok": True,
            "time": now.strftime("%-I:%M %p"),
            "current": current,
            "upcoming": upcoming,
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/today")
def api_today():
    try:
        now = now_local()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = now.replace(hour=23, minute=59, second=59)

        raw_events = _caldav_events_in_range(day_start, day_end)

        events = []
        for ev in raw_events:
            start_dt = ev.get("_start_dt")
            end_dt = ev.get("_end_dt")
            if not start_dt or not end_dt:
                continue
            if not isinstance(start_dt, datetime) or not isinstance(end_dt, datetime):
                continue
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=LOCAL_TZ)
            if end_dt.tzinfo is None:
                end_dt = end_dt.replace(tzinfo=LOCAL_TZ)

            events.append({
                "summary": ev.get("summary", "(no title)"),
                "start": start_dt.strftime("%-I:%M %p"),
                "end": end_dt.strftime("%-I:%M %p"),
                "start_hour": start_dt.hour + start_dt.minute / 60,
                "end_hour": end_dt.hour + end_dt.minute / 60,
                "color_id": ev.get("colorId"),
                "is_current": start_dt <= now < end_dt,
                "is_past": end_dt <= now,
            })

        return jsonify({"ok": True, "events": events, "now_hour": now.hour + now.minute / 60})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


if __name__ == "__main__":
    print("Calendar Dashboard starting on http://0.0.0.0:8420")
    app.run(host="0.0.0.0", port=8420, debug=False)
