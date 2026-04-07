#!/usr/bin/env python3
"""
Day planner calendar operations -- push, resume, log, status, swap, add, tomorrow, recap.
All operations respect fixed events and use the configured timezone.
"""

import sys
import os
import json
import argparse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# Bootstrap gcal_ops
GCAL_SKILL = os.path.expanduser("~/.claude/skills/gcal-api/scripts")
sys.path.insert(0, GCAL_SKILL)
from gcal_ops import get_service, now_local, create_event, safe_update_event, safe_delete_event, _extract_event_data

LOCAL_TZ = ZoneInfo("America/New_York")

# Events that never move (matched by substring) -- customize for your workflow
FIXED_KEYWORDS = ["Family Time"]


def _get_today_events(service, from_hour=0):
    """Get today's events starting from a given hour via CalDAV."""
    now = now_local()
    day_start = now.replace(hour=from_hour, minute=0, second=0, microsecond=0)
    day_end = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        results = service.date_search(start=day_start, end=day_end, expand=True)
    except Exception:
        return []
    events = []
    for ev in results:
        data = _extract_event_data(ev)
        if data:
            events.append(data)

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


def _is_fixed(summary):
    return any(k in summary for k in FIXED_KEYWORDS)


def _is_planner_created(event):
    """Check if an event was created by the planner."""
    desc = event.get("description", "") or ""
    return "[planner-created]" in desc


def _is_movable(event):
    """An event is only movable if it's planner-created AND not fixed AND not done."""
    summary = event.get("summary", "")
    return _is_planner_created(event) and not _is_fixed(summary) and not _is_done(summary)


def _is_done(summary):
    return summary.startswith("\u2705")


def _parse_dt(event, field="start"):
    dt_str = event[field].get("dateTime", "")
    if dt_str:
        return datetime.fromisoformat(dt_str)
    return None


def cmd_status(args):
    """Show current schedule status."""
    service = get_service()
    now = now_local()
    events = _get_today_events(service)

    print(f"  Now: {now.strftime('%I:%M %p %Z')}")
    print()

    current_block = None
    next_block = None

    for e in events:
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if not start or not end:
            continue

        marker = "  "
        if start <= now < end and not _is_done(s):
            marker = "\u25b6 "
            current_block = e
        elif start > now and next_block is None and not _is_done(s):
            marker = "  "
            if current_block is None:
                next_block = e

        status = ""
        if _is_done(s):
            status = " \u2705"
        elif _is_fixed(s):
            status = " \U0001f4cc"

        print(f"  {marker}{start.strftime('%H:%M')}-{end.strftime('%H:%M')} | {s}{status}")

    if current_block:
        end = _parse_dt(current_block, "end")
        remaining = int((end - now).total_seconds() / 60)
        print(f"\n  \u25b6 IN BLOCK: {current_block['summary']} ({remaining} min left)")
    elif next_block:
        start = _parse_dt(next_block, "start")
        until = int((start - now).total_seconds() / 60)
        print(f"\n  Next up: {next_block['summary']} in {until} min")


def cmd_push(args):
    """Push all future non-fixed, non-done events by N minutes."""
    minutes = args.minutes
    service = get_service()
    now = now_local()
    events = _get_today_events(service)
    shift = timedelta(minutes=minutes)

    fixed_boundary = None
    for e in events:
        start = _parse_dt(e, "start")
        if start and start > now and not _is_movable(e):
            fixed_boundary = start
            break

    shifted = 0
    dropped = 0
    for e in events:
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if not start or not end:
            continue

        if start < now or not _is_movable(e):
            continue

        new_start = start + shift
        new_end = end + shift

        if fixed_boundary:
            if new_start >= fixed_boundary:
                safe_delete_event(service, e["id"])
                print(f"  DROPPED: {s} (no room before {fixed_boundary.strftime('%H:%M')})")
                dropped += 1
                continue
            if new_end > fixed_boundary:
                new_end = fixed_boundary

        off = _fmt_offset(new_start)
        tz_name = str(LOCAL_TZ)
        e["start"] = {"dateTime": new_start.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}
        e["end"] = {"dateTime": new_end.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}
        safe_update_event(service, e["id"], e)
        print(f"  \u2713 {new_start.strftime('%H:%M')} {s}")
        shifted += 1

    print(f"\n  Shifted {shifted} events by {minutes} min. Dropped {dropped}.")


def cmd_resume(args):
    """Shift the next unfinished block to start now (or in N minutes)."""
    offset = args.minutes or 0
    service = get_service()
    now = now_local()
    target_start = now + timedelta(minutes=offset)
    minute = target_start.minute
    rounded = ((minute + 4) // 5) * 5
    if rounded >= 60:
        target_start = target_start.replace(hour=target_start.hour + 1, minute=0, second=0, microsecond=0)
    else:
        target_start = target_start.replace(minute=rounded, second=0, microsecond=0)

    events = _get_today_events(service)

    first_future = None
    for e in events:
        start = _parse_dt(e, "start")
        if start and start > now and _is_movable(e):
            first_future = e
            break

    if not first_future:
        print("  No upcoming blocks to resume.")
        return

    first_start = _parse_dt(first_future, "start")
    shift = target_start - first_start

    if abs(shift.total_seconds()) < 60:
        print(f"  Next block already starts at {first_start.strftime('%H:%M')}. No shift needed.")
        return

    print(f"  Shifting schedule by {int(shift.total_seconds()/60)} min to resume at {target_start.strftime('%H:%M')}")

    fixed_boundary = None
    for e in events:
        start = _parse_dt(e, "start")
        if start and start > now and not _is_movable(e):
            fixed_boundary = start
            break

    for e in events:
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if not start or not end:
            continue
        if start <= now or not _is_movable(e):
            continue

        new_start = start + shift
        new_end = end + shift

        if fixed_boundary:
            if new_start >= fixed_boundary:
                safe_delete_event(service, e["id"])
                print(f"  DROPPED: {s}")
                continue
            if new_end > fixed_boundary:
                new_end = fixed_boundary

        off = _fmt_offset(new_start)
        tz_name = str(LOCAL_TZ)
        e["start"] = {"dateTime": new_start.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}
        e["end"] = {"dateTime": new_end.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}
        safe_update_event(service, e["id"], e)
        print(f"  \u2713 {new_start.strftime('%H:%M')} {s}")


def cmd_log(args):
    """Mark the current or most recent block as done with a note."""
    service = get_service()
    now = now_local()
    events = _get_today_events(service)
    note = " ".join(args.note) if args.note else ""

    target = None
    for e in reversed(events):
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if not start or not end:
            continue
        if _is_done(s) or _is_fixed(s):
            continue
        if start <= now:
            target = e
            break

    if not target:
        print("  No block to log.")
        return

    old_summary = target.get("summary", "")
    # Strip leading emoji
    import re
    cleaned = re.sub(r'^[\U0001f300-\U0001fAFF\u2600-\u27BF\u2700-\u27BF\U0001f600-\U0001f64f\U0001f680-\U0001f6ff\u2702-\u27b0\U0001f1e0-\U0001f1ff\U0001f900-\U0001f9ff\U0001fa00-\U0001fa6f\U0001fa70-\U0001faff ]+', '', old_summary)
    target["summary"] = f"\u2705 {cleaned}"
    if note:
        existing_desc = target.get("description", "") or ""
        target["description"] = f"{existing_desc}\n\nACTUAL: {note}".strip()

    safe_update_event(service, target["id"], target)
    print(f"  \u2705 Logged: {target['summary']}")
    if note:
        print(f"  Note: {note}")


def _fmt_offset(dt):
    """Format a datetime's UTC offset for isoformat."""
    offset = dt.utcoffset()
    if offset is None:
        return "-05:00"
    total_seconds = int(offset.total_seconds())
    sign = "+" if total_seconds >= 0 else "-"
    total_seconds = abs(total_seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes = remainder // 60
    return f"{sign}{hours:02d}:{minutes:02d}"


def _set_event_time(event, start, end):
    """Update an event's start/end preserving correct UTC offset."""
    off = _fmt_offset(start)
    tz_name = str(LOCAL_TZ)
    event["start"] = {"dateTime": start.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}
    event["end"] = {"dateTime": end.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}


def _find_event_by_keyword(events, keyword):
    """Find a future non-done event matching a keyword (case-insensitive)."""
    kw = keyword.lower()
    for e in events:
        s = e.get("summary", "")
        if kw in s.lower() and not _is_done(s):
            return e
    return None


def cmd_swap(args):
    """Swap the time slots of two blocks (matched by keyword)."""
    service = get_service()
    events = _get_today_events(service)

    e1 = _find_event_by_keyword(events, args.block1)
    e2 = _find_event_by_keyword(events, args.block2)

    if not e1:
        print(f"  Could not find block matching '{args.block1}'")
        return
    if not e2:
        print(f"  Could not find block matching '{args.block2}'")
        return
    if e1["id"] == e2["id"]:
        print(f"  Both keywords match the same block: {e1.get('summary', '')}")
        return

    s1_start, s1_end = _parse_dt(e1, "start"), _parse_dt(e1, "end")
    s2_start, s2_end = _parse_dt(e2, "start"), _parse_dt(e2, "end")

    if not all([s1_start, s1_end, s2_start, s2_end]):
        print("  Could not parse times for one or both blocks.")
        return

    if not _is_movable(e1) or not _is_movable(e2):
        print("  Cannot swap -- only planner-created, non-fixed events can be swapped.")
        return

    dur1 = s1_end - s1_start
    dur2 = s2_end - s2_start

    _set_event_time(e1, s2_start, s2_start + dur1)
    _set_event_time(e2, s1_start, s1_start + dur2)

    safe_update_event(service, e1["id"], e1)
    safe_update_event(service, e2["id"], e2)

    print(f"  Swapped:")
    print(f"    {e1.get('summary', '')} \u2192 {s2_start.strftime('%H:%M')}")
    print(f"    {e2.get('summary', '')} \u2192 {s1_start.strftime('%H:%M')}")


def cmd_add(args):
    """Insert a new block at the next available slot."""
    title = args.title
    duration = args.duration
    service = get_service()
    now = now_local()
    events = _get_today_events(service)

    minute = now.minute
    rounded = ((minute + 4) // 5) * 5
    if rounded >= 60:
        candidate = now.replace(hour=now.hour + 1, minute=0, second=0, microsecond=0)
    else:
        candidate = now.replace(minute=rounded, second=0, microsecond=0)

    occupied = []
    for e in events:
        s = _parse_dt(e, "start")
        en = _parse_dt(e, "end")
        if s and en and en > now:
            occupied.append((s, en))
    occupied.sort()

    needed = timedelta(minutes=duration)
    end_of_day = now.replace(hour=23, minute=59, second=0, microsecond=0)

    slot_start = candidate
    for occ_start, occ_end in occupied:
        if slot_start + needed <= occ_start:
            break
        if occ_end > slot_start:
            slot_start = occ_end
            m = slot_start.minute
            r = ((m + 4) // 5) * 5
            if r >= 60:
                slot_start = slot_start.replace(hour=slot_start.hour + 1, minute=0, second=0, microsecond=0)
            else:
                slot_start = slot_start.replace(minute=r, second=0, microsecond=0)

    if slot_start + needed > end_of_day:
        print(f"  No {duration}-min slot available today.")
        return

    slot_end = slot_start + needed
    off = _fmt_offset(slot_start)
    start_iso = slot_start.strftime(f"%Y-%m-%dT%H:%M:%S{off}")
    end_iso = slot_end.strftime(f"%Y-%m-%dT%H:%M:%S{off}")

    event = create_event(
        service=service,
        title=title,
        start_iso=start_iso,
        end_iso=end_iso,
        description="[planner-created]",
    )
    print(f"  Added: {title}")
    print(f"  Time: {slot_start.strftime('%H:%M')}-{slot_end.strftime('%H:%M')}")


def cmd_tomorrow(args):
    """Preview tomorrow's schedule from backlog + today's carryover."""
    service = get_service()
    now = now_local()
    tomorrow = now + timedelta(days=1)

    t_start = tomorrow.replace(hour=0, minute=0, second=0, microsecond=0)
    t_end = (tomorrow + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        raw = service.date_search(start=t_start, end=t_end, expand=True)
        tomorrow_events = [_extract_event_data(ev) for ev in raw]
        tomorrow_events = [e for e in tomorrow_events if e]
    except Exception:
        tomorrow_events = []

    today_events = _get_today_events(service)
    carryover = []
    for e in today_events:
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        if start and start > now and not _is_done(s) and not _is_fixed(s):
            dur = _parse_dt(e, "end") - start if _parse_dt(e, "end") else timedelta(minutes=45)
            carryover.append((s, int(dur.total_seconds() / 60)))

    print(f"  Tomorrow: {tomorrow.strftime('%A, %B %d')}")
    print()

    if tomorrow_events:
        print("  Already scheduled:")
        for e in tomorrow_events:
            s = e.get("summary", "")
            start = _parse_dt(e, "start")
            end = _parse_dt(e, "end")
            if start and end:
                print(f"    {start.strftime('%H:%M')}-{end.strftime('%H:%M')} | {s}")
        print()

    if carryover:
        print("  Carryover from today (unfinished):")
        for title, dur in carryover:
            print(f"    - {title} ({dur} min)")
        print()

    if not tomorrow_events and not carryover:
        print("  Tomorrow is empty. Pick top 3-4 priorities from backlog.")
    else:
        print("  Ready to build schedule. Which priorities to slot in?")


def cmd_new(args):
    """New day startup -- full briefing with yesterday recap, today's schedule, gap scan."""
    service = get_service()
    now = now_local()

    print(f"  {'='*50}")
    print(f"  NEW DAY STARTUP -- {now.strftime('%A, %B %d, %Y')}")
    print(f"  Current time: {now.strftime('%I:%M %p %Z')}")
    print(f"  {'='*50}")

    # Yesterday Recap
    yesterday = now - timedelta(days=1)
    y_start = yesterday.replace(hour=6, minute=0, second=0, microsecond=0)
    y_end = yesterday.replace(hour=23, minute=59, second=59, microsecond=0)
    try:
        raw = service.date_search(start=y_start, end=y_end, expand=True)
        y_events = [_extract_event_data(ev) for ev in raw]
        y_events = [e for e in y_events if e]
    except Exception:
        y_events = []

    wins = []
    unfinished = []
    for e in y_events:
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if not start or not end:
            continue
        if _is_done(s):
            desc = e.get("description", "") or ""
            actual = ""
            for line in desc.split("\n"):
                if line.startswith("ACTUAL:"):
                    actual = line[7:].strip()
                    break
            wins.append((s.replace("\u2705 ", ""), start.strftime("%H:%M"), actual))
        elif _is_planner_created(e) and not _is_fixed(s):
            dur = int((end - start).total_seconds() / 60)
            unfinished.append((s, dur))

    print(f"\n  YESTERDAY ({yesterday.strftime('%A %b %d')}):")
    if wins:
        print(f"  Wins ({len(wins)}):")
        for title, time, actual in wins:
            line = f"    \u2705 {time} -- {title}"
            if actual:
                line += f" ({actual})"
            print(line)
    else:
        print("    No completed blocks logged.")

    if unfinished:
        print(f"  Unfinished ({len(unfinished)}) -- carryover candidates:")
        for title, dur in unfinished:
            print(f"    \u2192 {title} ({dur} min)")

    # Today's Schedule
    today_events = _get_today_events(service, from_hour=0)
    print(f"\n  TODAY'S SCHEDULE:")

    current_block = None
    next_block = None
    has_events = False

    for e in today_events:
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if not start or not end:
            if e.get("start", {}).get("date"):
                print(f"    ALL DAY | {s}")
                has_events = True
            continue

        has_events = True
        marker = "  "
        if start <= now < end and not _is_done(s):
            marker = "\u25b6 "
            current_block = e
        elif start > now and next_block is None and not _is_done(s):
            if current_block is None:
                next_block = e

        status = ""
        if _is_done(s):
            status = " \u2705"
        elif _is_fixed(s):
            status = " \U0001f4cc"

        print(f"    {marker}{start.strftime('%H:%M')}-{end.strftime('%H:%M')} | {s}{status}")

    if not has_events:
        print("    (empty -- needs planning)")

    if current_block:
        end = _parse_dt(current_block, "end")
        remaining = int((end - now).total_seconds() / 60)
        print(f"\n    \u25b6 IN BLOCK: {current_block['summary']} ({remaining} min left)")
    elif next_block:
        start = _parse_dt(next_block, "start")
        until = int((start - now).total_seconds() / 60)
        print(f"\n    Next up: {next_block['summary']} in {until} min")

    # Gap Scan
    scan_start = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if now < scan_start:
        scan_start = now
    gaps = []
    sorted_events = []
    for e in today_events:
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if start and end and end > scan_start and start < now:
            sorted_events.append((start, end, e.get("summary", "")))
    sorted_events.sort()

    cursor = scan_start
    for s, en, title in sorted_events:
        if s > cursor:
            gap_min = int((s - cursor).total_seconds() / 60)
            if gap_min >= 15:
                gaps.append((cursor, s, gap_min))
        if en > cursor:
            cursor = en
    if cursor < now:
        gap_min = int((now - cursor).total_seconds() / 60)
        if gap_min >= 15:
            gaps.append((cursor, now, gap_min))

    if gaps:
        print(f"\n  GAPS (unlogged time since 8 AM):")
        for g_start, g_end, g_min in gaps:
            print(f"    {g_start.strftime('%H:%M')}-{g_end.strftime('%H:%M')} ({g_min} min unlogged)")
        print("    Ask what happened before filling these.")
    else:
        if now > scan_start:
            print(f"\n  No calendar gaps since {scan_start.strftime('%H:%M')}.")

    # Dashboard check
    dashboard_running = False
    try:
        urllib.request.urlopen("http://localhost:8420/api/current", timeout=2)
        dashboard_running = True
    except Exception:
        pass

    if dashboard_running:
        print(f"\n  Calendar dashboard running at http://localhost:8420")
    else:
        print(f"\n  Calendar dashboard NOT running.")
        print(f"     Start it: cd calendar-app && python3 app.py &")

    # Quality Standards
    print(f"\n  {'_'*50}")
    print("  QUALITY STANDARDS (enforced this session):")
    print("    1. Check time FIRST -- every turn, before responding")
    print("    2. All blocks get DO/DON'T guardrails + DONE WHEN")
    print("    3. Links embedded in block descriptions")
    print("    4. 5-min time increments only")
    print("    5. Backlog items pulled into block descriptions")
    print("    6. Never delete past blocks (they're the work log)")
    print("    7. Never touch non-planner events (use safe_* functions)")
    print("    8. 45-50 min deep blocks, not 25 min Pomodoro")
    print("    9. Ask before logging -- never auto-mark done")
    print("   10. Delegate silently to helper via peer_msg.py")
    print(f"  {'_'*50}")
    print()
    print("  Ready to plan. What are today's top 3-4 priorities?")


def cmd_recap(args):
    """End-of-day recap: wins + what moved + tomorrow preview."""
    service = get_service()
    now = now_local()
    events = _get_today_events(service, from_hour=6)

    wins = []
    moved = []
    in_progress = []

    for e in events:
        s = e.get("summary", "")
        start = _parse_dt(e, "start")
        end = _parse_dt(e, "end")
        if not start or not end:
            continue

        if _is_done(s):
            desc = e.get("description", "") or ""
            actual = ""
            for line in desc.split("\n"):
                if line.startswith("ACTUAL:"):
                    actual = line[7:].strip()
                    break
            wins.append((s.replace("\u2705 ", ""), start.strftime("%H:%M"), actual))
        elif _is_fixed(s):
            continue
        elif start > now:
            dur = int((end - start).total_seconds() / 60)
            moved.append((s, dur))
        elif start <= now < end:
            remaining = int((end - now).total_seconds() / 60)
            in_progress.append((s, remaining))

    print(f"  Day Recap -- {now.strftime('%A, %B %d')}")
    print()

    if wins:
        print(f"  Wins ({len(wins)}):")
        for title, time, actual in wins:
            line = f"    \u2705 {time} -- {title}"
            if actual:
                line += f" ({actual})"
            print(line)
        print()

    if in_progress:
        print("  Still going:")
        for title, remaining in in_progress:
            print(f"    \u25b6 {title} ({remaining} min left)")
        print()

    if moved:
        print(f"  Moved to tomorrow ({len(moved)}):")
        for title, dur in moved:
            print(f"    \u2192 {title} ({dur} min)")
        print()

    total = len(wins)
    print(f"  Score: {total} blocks completed today.")
    if moved:
        print(f"  {len(moved)} blocks to carry forward.")


def main():
    parser = argparse.ArgumentParser(description="Day planner calendar operations")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="Show current schedule")

    p_push = sub.add_parser("push", help="Push future blocks by N minutes")
    p_push.add_argument("minutes", type=int, help="Minutes to shift")

    p_resume = sub.add_parser("resume", help="Shift next block to start now (or +N min)")
    p_resume.add_argument("minutes", type=int, nargs="?", default=0, help="Optional offset in minutes")

    p_log = sub.add_parser("log", help="Mark current/recent block as done")
    p_log.add_argument("note", nargs="*", help="Optional completion note")

    p_swap = sub.add_parser("swap", help="Swap two blocks' time slots")
    p_swap.add_argument("block1", help="Keyword matching first block")
    p_swap.add_argument("block2", help="Keyword matching second block")

    p_add = sub.add_parser("add", help="Insert new block at next available slot")
    p_add.add_argument("title", help="Block title")
    p_add.add_argument("duration", type=int, help="Duration in minutes")

    sub.add_parser("new", help="New day startup -- full briefing + quality standards")

    sub.add_parser("tomorrow", help="Preview/build tomorrow's schedule")

    sub.add_parser("recap", help="End-of-day wins + tomorrow preview")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    cmds = {
        "status": cmd_status, "push": cmd_push, "resume": cmd_resume,
        "log": cmd_log, "swap": cmd_swap, "add": cmd_add,
        "new": cmd_new, "tomorrow": cmd_tomorrow, "recap": cmd_recap,
    }
    cmds[args.command](args)


if __name__ == "__main__":
    main()
