#!/usr/bin/env python3
"""
Schedule builder -- create structured calendar blocks with DO/DON'T guardrails,
embedded links, and backlog-driven task descriptions.

Modes:
  single  -- Create one block from CLI args
  batch   -- Create multiple blocks from a JSON file
  bump N  -- Cascade all future planner-created events by N minutes
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# Bootstrap gcal_ops from gcal-api skill
GCAL_SKILL = os.path.expanduser("~/.claude/skills/gcal-api/scripts")
sys.path.insert(0, GCAL_SKILL)
from gcal_ops import get_service, now_local, create_event, safe_update_event, safe_delete_event, _extract_event_data

LOCAL_TZ = ZoneInfo("America/New_York")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
TEMPLATES_FILE = os.path.join(SKILL_DIR, "templates", "block_types.json")

# Events that never move -- customize these for your workflow
FIXED_KEYWORDS = ["Family Time"]

# Path to task backlog -- adjust to your repo location
BACKLOG_PATH = os.path.join(os.path.dirname(SKILL_DIR), os.pardir, "task-backlog.md")


def _resolve_backlog_ref(keyword):
    """Search task-backlog.md for lines matching keyword. Returns matched lines or None."""
    backlog = os.path.abspath(BACKLOG_PATH)
    if not os.path.exists(backlog):
        print(f"WARNING: Backlog not found at {backlog}")
        return None

    with open(backlog) as f:
        lines = f.readlines()

    kw = keyword.lower()
    matches = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("- [") and kw in stripped.lower():
            matches.append(stripped)

    if not matches:
        print(f"WARNING: No backlog match for '{keyword}'")
        return None

    return matches


def _load_templates():
    with open(TEMPLATES_FILE) as f:
        return json.load(f)


def _is_fixed(summary):
    return any(k in summary for k in FIXED_KEYWORDS)


def _is_planner_created(description):
    return "[planner-created]" in (description or "")


def _fmt_offset(dt):
    """Format a datetime's UTC offset (e.g. -05:00 or -04:00)."""
    offset = dt.utcoffset()
    if offset is None:
        return "-05:00"
    total_seconds = int(offset.total_seconds())
    sign = "+" if total_seconds >= 0 else "-"
    total_seconds = abs(total_seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes = remainder // 60
    return f"{sign}{hours:02d}:{minutes:02d}"


def _validate_block(block_type, block_def, templates):
    """Validate a block definition against its template. Returns list of errors."""
    if block_type not in templates:
        return [f"Unknown block type: {block_type}"]

    template = templates[block_type]
    errors = []
    validation = template.get("validation", {})

    for field, rules in validation.items():
        values = block_def.get(field)
        if values is None:
            values = []
        elif isinstance(values, str):
            values = [values]
        count = len(values)

        if count < rules["min"]:
            errors.append(f"{block_type} requires at least {rules['min']} '{field}' item(s), got {count}")
        if count > rules["max"]:
            errors.append(f"{block_type} allows at most {rules['max']} '{field}' item(s), got {count}")

    if not template.get("all_day") and not block_def.get("start"):
        errors.append("--start is required")

    return errors


def _build_description(block_type, block_def, templates):
    """Assemble the rich description from block definition."""
    if block_type == "family":
        return templates["family"]["description_skeleton"]

    sections = []

    do_items = block_def.get("do", [])
    if do_items:
        items = "\n".join(f"\u2022 {item}" for item in do_items)
        sections.append(f"\u2705 DO:\n{items}")

    checklist = block_def.get("checklist", [])
    if checklist:
        items = "\n".join(f"\u2022 {item}" for item in checklist)
        sections.append(f"\U0001f4cb CHECKLIST:\n{items}")

    dont_items = block_def.get("dont", [])
    if dont_items:
        items = "\n".join(f"\u2022 {item}" for item in dont_items)
        sections.append(f"\U0001f6ab DON'T:\n{items}")

    links = block_def.get("links", [])
    if links:
        items = "\n".join(f"\u2022 {link}" for link in links)
        sections.append(f"\U0001f517 LINKS:\n{items}")

    phone = block_def.get("phone")
    if phone:
        sections.append(f"\U0001f4de CALL: {phone}")

    traps = block_def.get("trap", [])
    if traps:
        items = "\n".join(f"\u2022 {t}" for t in traps)
        sections.append(f"\u26a0\ufe0f DISTRACTION TRAP:\n{items}")

    notes = block_def.get("note", [])
    if notes:
        items = "\n".join(f"\u2022 {n}" for n in notes)
        sections.append(f"\U0001f4a1 STRATEGIC NOTES:\n{items}")

    copy_paste = block_def.get("copy_paste", [])
    if copy_paste:
        items = "\n".join(copy_paste)
        sections.append(f"\U0001f4cb Copy-paste:\n{items}")

    timing = block_def.get("timing", [])
    if timing:
        items = "\n".join(f"\u2022 {t}" for t in timing)
        sections.append(f"\u23f3 TIMING:\n{items}")

    backlog_source = block_def.get("backlog_source")
    if backlog_source:
        items = "\n".join(f"\u2022 {line}" for line in backlog_source)
        sections.append(f"\U0001f4cc BACKLOG SOURCE:\n{items}")

    backlog = block_def.get("backlog_summary")
    if backlog:
        sections.append(f"\U0001f4dd BACKLOG:\n{backlog}")

    done_when = block_def.get("done_when")
    if done_when:
        if isinstance(done_when, list):
            done_when = done_when[0]
        sections.append(f"DONE WHEN: {done_when}")

    sections.append("[planner-created]")

    return "\n\n".join(sections)


def _build_title(block_type, block_def, templates):
    """Build the event title from template format."""
    template = templates[block_type]
    fmt = template["title_format"]

    return fmt.format(
        emoji=block_def.get("emoji", "\U0001f4cc"),
        task=block_def.get("task", block_def.get("activity", "")),
        activity=block_def.get("activity", block_def.get("task", "")),
        block_num=block_def.get("block_num", ""),
    )


def _create_single_block(block_def, templates, service=None):
    """Create a single calendar block. Returns the created event."""
    block_type = block_def["type"]

    errors = _validate_block(block_type, block_def, templates)
    if errors:
        print(f"Validation failed for {block_type} block:")
        for e in errors:
            print(f"   \u2022 {e}")
        sys.exit(1)

    title = _build_title(block_type, block_def, templates)
    description = _build_description(block_type, block_def, templates)

    color_id = block_def.get("color") or templates[block_type].get("default_color")
    is_all_day = templates[block_type].get("all_day", False)

    if service is None:
        service = get_service()

    if is_all_day:
        start_date = block_def.get("start", block_def.get("date", ""))
        event = create_event(
            service=service,
            title=title,
            start_iso=start_date,
            description=description,
            color_id=color_id,
            all_day=True,
        )
        print(f"\u2705 {title}")
        print(f"   All day: {start_date}")
    else:
        duration = block_def.get("duration", templates[block_type]["default_duration"])
        start_iso = block_def["start"]

        start_dt = datetime.fromisoformat(start_iso)
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=LOCAL_TZ)
        end_dt = start_dt + timedelta(minutes=duration)
        end_iso = end_dt.strftime(f"%Y-%m-%dT%H:%M:%S{_fmt_offset(end_dt)}")

        event = create_event(
            service=service,
            title=title,
            start_iso=start_iso,
            end_iso=end_iso,
            description=description,
            color_id=color_id,
        )
        print(f"\u2705 {title}")
        print(f"   {start_dt.strftime('%I:%M %p')} - {end_dt.strftime('%I:%M %p')} ({duration} min)")

    return event


def cmd_single(args):
    """Create a single block from CLI arguments."""
    templates = _load_templates()

    block_def = {
        "type": args.type,
        "task": args.task,
        "activity": args.task,
        "emoji": args.emoji or "\U0001f4cc",
        "block_num": args.block_num,
        "start": args.start,
        "duration": args.duration,
        "do": args.do or [],
        "dont": args.dont or [],
        "done_when": args.done_when,
        "checklist": args.checklist or [],
        "links": args.link or [],
        "phone": args.phone,
        "trap": args.trap or [],
        "note": args.note or [],
        "copy_paste": args.copy_paste or [],
        "timing": args.timing or [],
        "backlog_summary": args.backlog_summary,
        "color": args.color,
    }

    if args.backlog_ref:
        matches = _resolve_backlog_ref(args.backlog_ref)
        if matches:
            block_def["backlog_source"] = matches

    if args.duration is None and "default_duration" in templates[args.type]:
        block_def["duration"] = templates[args.type]["default_duration"]

    _create_single_block(block_def, templates)


def cmd_batch(args):
    """Create multiple blocks from a JSON schedule file."""
    templates = _load_templates()

    with open(args.schedule) as f:
        blocks = json.load(f)

    if not isinstance(blocks, list):
        print("JSON must be an array of block definitions")
        sys.exit(1)

    service = get_service()
    created = 0

    for i, block_def in enumerate(blocks):
        if "type" not in block_def:
            print(f"Block {i} missing 'type' field")
            sys.exit(1)

        for field in ["do", "dont", "checklist", "links", "trap", "note", "copy_paste", "timing"]:
            val = block_def.get(field)
            if isinstance(val, str):
                block_def[field] = [val]

        if "activity" in block_def and "task" not in block_def:
            block_def["task"] = block_def["activity"]
        elif "task" in block_def and "activity" not in block_def:
            block_def["activity"] = block_def["task"]

        backlog_ref = block_def.pop("backlog_ref", None)
        if backlog_ref:
            matches = _resolve_backlog_ref(backlog_ref)
            if matches:
                block_def["backlog_source"] = matches

        _create_single_block(block_def, templates, service=service)
        created += 1
        print()

    print(f"Created {created} blocks.")


def cmd_bump(args):
    """Cascade all future planner-created events by N minutes."""
    minutes = args.minutes
    service = get_service()
    now = now_local()
    shift = timedelta(minutes=minutes)

    day_start = now
    day_end = (now + timedelta(days=2)).replace(hour=6, minute=0, second=0, microsecond=0)
    try:
        raw = service.date_search(start=day_start, end=day_end, expand=True)
        events = [_extract_event_data(ev) for ev in raw]
        events = [e for e in events if e]
    except Exception:
        events = []

    fixed_boundary = None
    for e in events:
        summary = e.get("summary", "")
        start_str = e["start"].get("dateTime", "")
        if start_str and _is_fixed(summary):
            start = datetime.fromisoformat(start_str)
            if start > now:
                fixed_boundary = start
                break

    shifted = 0
    dropped = 0

    for e in events:
        summary = e.get("summary", "")
        desc = e.get("description", "") or ""
        start_str = e["start"].get("dateTime", "")
        end_str = e["end"].get("dateTime", "")

        if not start_str or not end_str:
            continue

        start = datetime.fromisoformat(start_str)
        end = datetime.fromisoformat(end_str)

        if start <= now:
            continue
        if not _is_planner_created(desc):
            continue
        if _is_fixed(summary):
            continue

        new_start = start + shift
        new_end = end + shift

        if fixed_boundary:
            if new_start >= fixed_boundary:
                safe_delete_event(service, e["id"])
                print(f"  DROPPED: {summary} (no room before {fixed_boundary.strftime('%H:%M')})")
                dropped += 1
                continue
            if new_end > fixed_boundary:
                new_end = fixed_boundary

        off = _fmt_offset(new_start)
        tz_name = str(LOCAL_TZ)
        e["start"] = {"dateTime": new_start.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}
        e["end"] = {"dateTime": new_end.strftime(f"%Y-%m-%dT%H:%M:%S{off}"), "timeZone": tz_name}
        safe_update_event(service, e["id"], e)
        print(f"  \u2713 {new_start.strftime('%H:%M')} {summary}")
        shifted += 1

    print(f"\n  Bumped {shifted} planner-created events by {minutes} min. Dropped {dropped}.")


def main():
    parser = argparse.ArgumentParser(description="Schedule builder -- structured calendar blocks")
    sub = parser.add_subparsers(dest="command")

    p_single = sub.add_parser("single", help="Create one block")
    _valid_types = list(_load_templates().keys())
    p_single.add_argument("--type", required=True, choices=_valid_types, help="Block type")
    p_single.add_argument("--task", default="", help="Task or activity name")
    p_single.add_argument("--emoji", default=None, help="Emoji prefix for title")
    p_single.add_argument("--block-num", type=int, default=None, help="Block number (deep_work)")
    p_single.add_argument("--start", required=True, help="Start time ISO 8601 or YYYY-MM-DD for all-day")
    p_single.add_argument("--duration", type=int, default=None, help="Duration in minutes")
    p_single.add_argument("--do", action="append", help="DO item (repeatable)")
    p_single.add_argument("--dont", action="append", help="DON'T item (repeatable)")
    p_single.add_argument("--done-when", default=None, help="Completion criteria")
    p_single.add_argument("--checklist", action="append", help="Checklist item (admin)")
    p_single.add_argument("--link", action="append", help="Link to embed (repeatable)")
    p_single.add_argument("--phone", default=None, help="Phone number for call blocks")
    p_single.add_argument("--trap", action="append", help="Distraction trap warning")
    p_single.add_argument("--note", action="append", help="Strategic note")
    p_single.add_argument("--copy-paste", action="append", dest="copy_paste", help="Copy-paste snippet")
    p_single.add_argument("--timing", action="append", help="Timing note")
    p_single.add_argument("--backlog-summary", default=None, dest="backlog_summary", help="Inline backlog summary")
    p_single.add_argument("--backlog-ref", default=None, dest="backlog_ref", help="Keyword to search in task-backlog.md")
    p_single.add_argument("--color", default=None, help="Calendar colorId (1-11, maps to Apple colors)")

    p_batch = sub.add_parser("batch", help="Create blocks from JSON file")
    p_batch.add_argument("--schedule", required=True, help="Path to JSON schedule file")

    p_bump = sub.add_parser("bump", help="Cascade planner-created events by N minutes")
    p_bump.add_argument("minutes", type=int, help="Minutes to shift forward")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    cmds = {"single": cmd_single, "batch": cmd_batch, "bump": cmd_bump}
    cmds[args.command](args)


if __name__ == "__main__":
    main()
