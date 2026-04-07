#!/usr/bin/env python3
"""
Portable Apple Calendar (CalDAV) operations library.
All paths are relative to the skill directory (parent of scripts/).

Provides the same interface as the Google Calendar version so all
downstream tools (build_blocks, planner_ops, calendar-app) work unchanged.

Usage as CLI:
  python3 gcal_ops.py list [--days N]
  python3 gcal_ops.py rename <event_uid> <title>
  python3 gcal_ops.py find <start_iso> [--title-contains TEXT]
  python3 gcal_ops.py create <title> <start_iso> <end_iso>

Usage as library:
  from gcal_ops import get_service, list_events, rename_event, find_event, create_event
"""

import json
import os
import subprocess
import sys
import uuid as _uuid
from datetime import datetime, timedelta, timezone, date as _date_type
from zoneinfo import ZoneInfo

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
CREDS_FILE = os.path.join(SKILL_DIR, "assets", "credentials.json")
REQUIREMENTS_FILE = os.path.join(SKILL_DIR, "requirements.txt")

# Canonical timezone -- change this to your local timezone
LOCAL_TZ = ZoneInfo("America/New_York")


def now_local():
    """Return current datetime in local timezone."""
    return datetime.now(LOCAL_TZ)


def _ensure_deps():
    """Auto-install dependencies from requirements.txt if missing."""
    try:
        import caldav  # noqa: F401
        import icalendar  # noqa: F401
    except ImportError:
        print("Installing CalDAV dependencies...")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-q", "-r", REQUIREMENTS_FILE],
            stdout=subprocess.DEVNULL,
        )


def _load_creds():
    """Load CalDAV credentials from assets/credentials.json."""
    if not os.path.exists(CREDS_FILE):
        print(f"ERROR: No credentials found at {CREDS_FILE}")
        print("Create assets/credentials.json with caldav_url, username, password, calendar_name.")
        sys.exit(1)
    with open(CREDS_FILE) as f:
        return json.load(f)


def get_service():
    """Connect to CalDAV server and return the target calendar object."""
    _ensure_deps()
    import caldav

    creds = _load_creds()
    client = caldav.DAVClient(
        url=creds["caldav_url"],
        username=creds["username"],
        password=creds["password"],
    )
    principal = client.principal()
    calendars = principal.calendars()

    target_name = creds.get("calendar_name", "Calendar")
    for cal in calendars:
        if cal.name == target_name:
            return cal

    for cal in calendars:
        if cal.name and cal.name.lower() == target_name.lower():
            return cal

    if calendars:
        print(f"WARNING: Calendar '{target_name}' not found. Using '{calendars[0].name}'.")
        return calendars[0]

    print("ERROR: No calendars found on this CalDAV account.")
    sys.exit(1)


def _extract_event_data(event):
    """Extract a dict of event data from a CalDAV event object."""
    import icalendar

    cal = icalendar.Calendar.from_ical(event.data)
    for component in cal.walk():
        if component.name != "VEVENT":
            continue

        uid = str(component.get("UID", ""))
        summary = str(component.get("SUMMARY", "(no title)"))
        description = str(component.get("DESCRIPTION", "")) if component.get("DESCRIPTION") else ""

        dtstart = component.get("DTSTART")
        dtend = component.get("DTEND")

        start_dt = dtstart.dt if dtstart else None
        end_dt = dtend.dt if dtend else None

        is_all_day = False
        if start_dt and not isinstance(start_dt, datetime):
            is_all_day = True
            start_iso = start_dt.isoformat()
            end_iso = end_dt.isoformat() if end_dt else start_iso
        else:
            if start_dt and start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=LOCAL_TZ)
            if end_dt and end_dt.tzinfo is None:
                end_dt = end_dt.replace(tzinfo=LOCAL_TZ)
            start_iso = start_dt.isoformat() if start_dt else ""
            end_iso = end_dt.isoformat() if end_dt else ""

        color_id = None
        apple_color = component.get("X-APPLE-CALENDAR-COLOR")
        if apple_color:
            color_id = _apple_color_to_id(str(apple_color))

        return {
            "id": uid,
            "summary": summary,
            "description": description,
            "start": {"dateTime": start_iso} if not is_all_day else {"date": start_iso},
            "end": {"dateTime": end_iso} if not is_all_day else {"date": end_iso},
            "colorId": color_id,
            "_caldav_event": event,
            "_start_dt": start_dt,
            "_end_dt": end_dt,
        }
    return None


def _apple_color_to_id(hex_color):
    """Map Apple calendar hex colors to Google-style colorId numbers."""
    color_map = {
        "#1badf8": "7",
        "#cc73e1": "1",
        "#63da38": "2",
        "#ff9500": "6",
        "#ff2d55": "4",
        "#5856d6": "9",
        "#ffcc00": "5",
        "#a2845e": "8",
    }
    hex_lower = hex_color.lower()[:7]
    return color_map.get(hex_lower)


def _id_to_apple_color(color_id):
    """Map Google colorId to Apple calendar hex color."""
    id_map = {
        "1": "#cc73e1",
        "2": "#63da38",
        "4": "#ff2d55",
        "5": "#ffcc00",
        "6": "#ff9500",
        "7": "#1badf8",
        "8": "#a2845e",
        "9": "#5856d6",
        "11": "#ff2d55",
    }
    return id_map.get(str(color_id))


def list_events(service=None, days=7, max_results=20):
    """List upcoming calendar events."""
    if service is None:
        service = get_service()

    now = datetime.now(timezone.utc)
    end = now + timedelta(days=days)

    results = service.date_search(start=now, end=end, expand=True)

    events = []
    for ev in results:
        data = _extract_event_data(ev)
        if data:
            events.append(data)

    def sort_key(e):
        dt = e.get("_start_dt")
        if dt is None:
            return datetime.max.replace(tzinfo=timezone.utc)
        if not isinstance(dt, datetime):
            return datetime.combine(dt, datetime.min.time()).replace(tzinfo=timezone.utc)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt

    events.sort(key=sort_key)
    return events[:max_results]


def find_event(service=None, start_iso=None, title_contains=None):
    """Find events at a specific time, optionally filtering by title."""
    if service is None:
        service = get_service()

    dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL_TZ)
    end_dt = dt + timedelta(minutes=60)

    results = service.date_search(start=dt, end=end_dt, expand=True)

    events = []
    for ev in results:
        data = _extract_event_data(ev)
        if data:
            if title_contains and title_contains.lower() not in data.get("summary", "").lower():
                continue
            events.append(data)
    return events


def _find_event_by_uid(service, uid):
    """Find a CalDAV event by UID."""
    try:
        return service.event_by_uid(uid)
    except Exception:
        now = datetime.now(timezone.utc)
        results = service.date_search(
            start=now - timedelta(days=30),
            end=now + timedelta(days=30),
            expand=False,
        )
        for ev in results:
            data = _extract_event_data(ev)
            if data and data["id"] == uid:
                return ev
        return None


def _is_planner_owned(event_data):
    """Check if an event was created by the planner."""
    if isinstance(event_data, dict):
        desc = event_data.get("description", "") or ""
    else:
        desc = str(event_data) if event_data else ""
    return "[planner-created]" in desc


def safe_update_event(service, event_id, body):
    """Update a calendar event ONLY if it's planner-created.

    body is a dict with keys: summary, description, start, end (Google-format compatible).
    """
    _ensure_deps()
    import icalendar

    ev = _find_event_by_uid(service, event_id)
    if ev is None:
        raise ValueError(f"Event {event_id} not found")

    data = _extract_event_data(ev)
    desc_to_check = body.get("description", "") or ""
    if not _is_planner_owned(data) and "[planner-created]" not in desc_to_check:
        raise ValueError(
            f"BLOCKED: Cannot update event '{data.get('summary', '?')}' -- "
            f"not planner-created."
        )

    cal = icalendar.Calendar.from_ical(ev.data)
    for component in cal.walk():
        if component.name != "VEVENT":
            continue

        if "summary" in body:
            component["SUMMARY"] = body["summary"]
        if "description" in body:
            component["DESCRIPTION"] = body["description"]

        if "start" in body:
            start_str = body["start"].get("dateTime", body["start"].get("date", ""))
            if start_str:
                dt = datetime.fromisoformat(start_str)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=LOCAL_TZ)
                component.pop("DTSTART", None)
                component.add("DTSTART", dt)

        if "end" in body:
            end_str = body["end"].get("dateTime", body["end"].get("date", ""))
            if end_str:
                dt = datetime.fromisoformat(end_str)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=LOCAL_TZ)
                component.pop("DTEND", None)
                component.add("DTEND", dt)
        break

    ev.data = cal.to_ical().decode("utf-8")
    ev.save()
    return _extract_event_data(ev)


def safe_delete_event(service, event_id):
    """Delete a calendar event ONLY if it's planner-created."""
    ev = _find_event_by_uid(service, event_id)
    if ev is None:
        raise ValueError(f"Event {event_id} not found")

    data = _extract_event_data(ev)
    if not _is_planner_owned(data):
        raise ValueError(
            f"BLOCKED: Cannot delete event '{data.get('summary', '?')}' -- "
            f"not planner-created."
        )
    ev.delete()


def rename_event(service=None, event_id=None, new_title=None):
    """Rename a calendar event by UID. Only works on planner-created events."""
    if service is None:
        service = get_service()

    ev = _find_event_by_uid(service, event_id)
    if ev is None:
        raise ValueError(f"Event {event_id} not found")

    data = _extract_event_data(ev)
    if not _is_planner_owned(data):
        raise ValueError(
            f"BLOCKED: Cannot rename event '{data.get('summary', '?')}' -- "
            f"not planner-created."
        )

    body = {
        "summary": new_title,
        "description": data.get("description", ""),
        "start": data.get("start", {}),
        "end": data.get("end", {}),
    }
    return safe_update_event(service, event_id, body)


def create_event(service=None, title=None, start_iso=None, end_iso=None,
                 attendees=None, description=None, location=None,
                 is_work_log=False, color_id=None, all_day=False):
    """Create a new calendar event via CalDAV.

    Maintains the same interface as the Google Calendar version.
    """
    _ensure_deps()
    import icalendar

    if service is None:
        service = get_service()

    if not all_day:
        current = now_local()
        try:
            event_start = datetime.fromisoformat(start_iso)
            if event_start.tzinfo is None:
                event_start = event_start.replace(tzinfo=LOCAL_TZ)
            if event_start < current and not is_work_log:
                print(f"WARNING: Event '{title}' starts in the past ({start_iso}). "
                      f"Current time is {current.strftime('%I:%M %p %Z')}. "
                      f"Set is_work_log=True if this is a retroactive entry.")
        except (ValueError, TypeError):
            pass

    cal = icalendar.Calendar()
    cal.add("prodid", "-//Day Planner Agent//EN")
    cal.add("version", "2.0")

    event = icalendar.Event()
    event_uid = str(_uuid.uuid4())
    event.add("uid", event_uid)
    event.add("summary", title)
    event.add("dtstamp", datetime.now(timezone.utc))

    if all_day:
        start_date = _date_type.fromisoformat(start_iso[:10])
        event.add("dtstart", start_date)
        if end_iso:
            end_date = _date_type.fromisoformat(end_iso[:10])
        else:
            end_date = start_date + timedelta(days=1)
        event.add("dtend", end_date)
    else:
        start_dt = datetime.fromisoformat(start_iso)
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=LOCAL_TZ)
        event.add("dtstart", start_dt)

        end_dt = datetime.fromisoformat(end_iso)
        if end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=LOCAL_TZ)
        event.add("dtend", end_dt)

    if description:
        event.add("description", description)
    if location:
        event.add("location", location)
    if color_id:
        apple_color = _id_to_apple_color(color_id)
        if apple_color:
            event.add("X-APPLE-CALENDAR-COLOR", apple_color)

    cal.add_component(event)
    ical_data = cal.to_ical().decode("utf-8")
    service.save_event(ical_data)

    return {
        "id": event_uid,
        "summary": title,
        "htmlLink": "",
        "start": {"dateTime": start_iso} if not all_day else {"date": start_iso[:10]},
        "end": {"dateTime": end_iso} if not all_day else {"date": end_iso[:10] if end_iso else ""},
    }


# -- CLI ----------------------------------------------------------------------

def _format_event(event):
    start = event["start"].get("dateTime", event["start"].get("date", "?"))
    uid_short = event["id"][:12] if event.get("id") else "?"
    return f"  {start}  {event.get('summary', '(no title)')}  [{uid_short}...]"


def main():
    if len(sys.argv) < 2:
        print("Usage: gcal_ops.py <list|find|rename|create> [args]")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "list":
        days = 7
        for i, arg in enumerate(sys.argv[2:]):
            if arg == "--days" and i + 1 < len(sys.argv[2:]):
                days = int(sys.argv[2:][i + 1])
        events = list_events(days=days)
        if not events:
            print("No upcoming events.")
        for e in events:
            print(_format_event(e))

    elif cmd == "find":
        if len(sys.argv) < 3:
            print("Usage: gcal_ops.py find <start_iso> [--title-contains TEXT]")
            sys.exit(1)
        start = sys.argv[2]
        title_filter = None
        if "--title-contains" in sys.argv:
            idx = sys.argv.index("--title-contains")
            title_filter = sys.argv[idx + 1]
        events = find_event(start_iso=start, title_contains=title_filter)
        for e in events:
            print(_format_event(e))

    elif cmd == "rename":
        if len(sys.argv) < 4:
            print("Usage: gcal_ops.py rename <event_uid> <new_title>")
            sys.exit(1)
        updated = rename_event(event_id=sys.argv[2], new_title=" ".join(sys.argv[3:]))
        print(f"Renamed to: {updated['summary']}")

    elif cmd == "create":
        if len(sys.argv) < 5:
            print("Usage: gcal_ops.py create <title> <start_iso> <end_iso>")
            sys.exit(1)
        title, start, end = sys.argv[2], sys.argv[3], sys.argv[4]
        event = create_event(title=title, start_iso=start, end_iso=end)
        print(f"Created: {event['id']}")

    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    main()
