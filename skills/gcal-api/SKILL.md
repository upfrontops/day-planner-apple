---
name: gcal-api
description: Apple Calendar (CalDAV) operations -- list, create, rename, and find calendar events. This skill should be used when the user asks to check calendar availability, schedule meetings, rename calendar events, look up upcoming events, or interact with their calendar in any way. Trigger phrases include "check my calendar", "schedule a meeting", "rename calendar event", "upcoming events", "calendar", "book a time", "what's on my calendar".
---

# Apple Calendar API (CalDAV)

## Overview

Portable Apple Calendar skill using the CalDAV protocol for listing, creating, finding, and renaming events. Works with iCloud Calendar, self-hosted CalDAV servers, or any CalDAV-compatible provider. All scripts use relative paths -- the skill works from any directory on any machine.

## Self-Contained Setup

**Scripts auto-install Python dependencies** (`caldav`, `icalendar`, `python-dateutil`) from the bundled `requirements.txt` on first run.

**To install on a new machine/project:**
1. Copy the entire `gcal-api/` folder to `~/.claude/skills/`
2. Run any command -- deps install automatically

**Authentication:**
Credentials live in `assets/credentials.json`:

```json
{
  "caldav_url": "https://caldav.icloud.com",
  "username": "your-apple-id@icloud.com",
  "password": "your-app-specific-password",
  "calendar_name": "Calendar"
}
```

### Setting Up iCloud:
1. Go to https://appleid.apple.com/account/manage
2. Sign in, go to **App-Specific Passwords**
3. Generate a new password for "Day Planner"
4. Save it in `assets/credentials.json`

### Other CalDAV Providers:
- **Fastmail**: `https://caldav.fastmail.com/dav/calendars/user/you@fastmail.com/`
- **Nextcloud**: `https://your-server.com/remote.php/dav/calendars/username/`
- **Radicale**: `https://your-server.com/username/`
- **Baikal**: `https://your-server.com/dav.php/calendars/username/`

## Operations

### List Upcoming Events

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gcal_ops.py list             # Next 7 days
python3 ${CLAUDE_SKILL_DIR}/scripts/gcal_ops.py list --days 14    # Next 14 days
```

### Find Events at a Specific Time

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gcal_ops.py find 2026-03-05T14:00:00
python3 ${CLAUDE_SKILL_DIR}/scripts/gcal_ops.py find 2026-03-05T14:00:00 --title-contains "Meeting"
```

### Rename an Event

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gcal_ops.py rename <event_uid> New Title Here
```

### Create an Event

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gcal_ops.py create "Sales Call" 2026-03-05T14:00:00-05:00 2026-03-05T14:30:00-05:00
```

### Using as a Python Library

```python
import sys, os
sys.path.insert(0, os.path.join(os.environ.get("CLAUDE_SKILL_DIR", "."), "scripts"))
from gcal_ops import get_service, list_events, find_event, rename_event, create_event

cal = get_service()
events = list_events(cal, days=7)
```

## Important Notes

- **Timezone: Configurable via LOCAL_TZ in gcal_ops.py** (default: America/New_York).
- **ALWAYS check current time before creating/updating events.** Call `now_local()` first.
- **Retrospective work log entries ARE allowed.** Use `is_work_log=True` when creating these.
- **Calendar = both planner AND work log.** Past events reflect actuals, future events reflect the plan.
- Credentials are stored locally -- never committed to git.

## Resources

### scripts/
- `gcal_ops.py` -- All calendar operations (CLI + importable library)

### assets/
- `credentials.json` -- CalDAV server URL + credentials
