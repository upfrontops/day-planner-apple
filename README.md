# Day Planner Agent (Apple Calendar)

A scheduling-first AI agent for Claude Code that manages your day through Apple Calendar (CalDAV), with structured focus blocks, accountability, self-care tracking, and multi-agent coordination.

## What This Is

A complete day-planning system that runs as a Claude Code agent. It creates structured calendar blocks with DO/DON'T guardrails, tracks your work log, manages block transitions, and keeps your schedule realistic. Uses the CalDAV protocol -- works with iCloud Calendar, Fastmail, Nextcloud, or any CalDAV-compatible server.

## Features

- **Apple Calendar Integration** -- uses CalDAV protocol, works with iCloud, Fastmail, Nextcloud, Radicale, Baikal, etc.
- **Structured Calendar Blocks** -- deep work, breaks, admin, meals, self-care -- each with validated DO/DON'T guardrails and completion criteria
- **Real-time Dashboard** -- Flask web app with countdown timer, guardrail display, and schedule overlay
- **Planner Commands** -- `/status`, `/push`, `/resume`, `/log`, `/swap`, `/add`, `/tomorrow`, `/recap`
- **Multi-Agent Coordination** -- file-based peer messaging between planner and helper agents
- **Gmail API** -- multi-account email with AI-powered triage
- **Weather-Aware Scheduling** -- NWS forecast integration for outdoor activity planning
- **Driving Directions** -- route planning via OpenWebNinja API (Google Maps data)
- **Yelp Business Search** -- local business/restaurant search

## Installation

### 1. Clone the repo

```bash
git clone https://github.com/upfrontops/day-planner-apple.git
cd day-planner-apple
```

### 2. Install skills into Claude Code

```bash
mkdir -p ~/.claude/skills
for skill in gcal-api gmail-api schedule-builder planner-commands driving-directions yelp-search; do
  ln -sf "$(pwd)/skills/$skill" ~/.claude/skills/$skill
done
```

### 3. Set up Apple Calendar

Run the interactive setup:

```bash
python3 skills/gcal-api/scripts/auth_flow.py
```

This will:
1. Ask for your CalDAV provider (iCloud, Fastmail, Nextcloud, or custom)
2. Collect credentials (Apple ID + app-specific password for iCloud)
3. Test the connection
4. Let you choose which calendar to use
5. Save credentials to `skills/gcal-api/assets/credentials.json`

#### Manual Setup (Alternative)

Create `skills/gcal-api/assets/credentials.json`:

```json
{
  "caldav_url": "https://caldav.icloud.com",
  "username": "your-apple-id@icloud.com",
  "password": "your-app-specific-password",
  "calendar_name": "Calendar"
}
```

**For iCloud:** Generate an app-specific password at https://appleid.apple.com/account/manage

### 4. Set up Gmail API (optional)

1. Create a Google Cloud project and enable the **Gmail API**
2. Create OAuth 2.0 credentials and save as `skills/gmail-api/assets/oauth_credentials.json`
3. Run: `python3 skills/gmail-api/scripts/auth_flow.py`

### 5. Configure environment (optional)

```bash
cp .env.example .env
# Edit .env with your OpenWebNinja API key
```

### 6. Start the dashboard (optional)

```bash
pip install flask
cd calendar-app && python3 app.py &
# Opens on http://localhost:8420
```

## How It Works

### Calendar Ownership Model

Events created by the planner have `[planner-created]` in their description. The system enforces that only these events can be modified or deleted -- external events are always read-only.

### Supported CalDAV Providers

| Provider | CalDAV URL |
|----------|-----------|
| **iCloud** | `https://caldav.icloud.com` |
| **Fastmail** | `https://caldav.fastmail.com/dav/calendars/user/EMAIL/` |
| **Nextcloud** | `https://SERVER/remote.php/dav/calendars/USER/` |
| **Radicale** | `https://SERVER/USER/` |
| **Baikal** | `https://SERVER/dav.php/calendars/USER/` |

### Block Types

| Type | Default | Color | Required Fields |
|------|---------|-------|-----------------|
| `deep_work` | 50 min | Blueberry (9) | 2-4 DO, 1-3 DON'T, DONE WHEN |
| `break` | 10 min | Sage (2) | 1+ DO, 1+ DON'T |
| `admin` | 30 min | Graphite (8) | 1+ checklist, 1+ DON'T |
| `meal` | 30 min | Tangerine (6) | 1+ DO |
| `self_care` | 30 min | Lavender (1) | 1+ DO, 1+ DON'T |
| `family` | 30 min | Flamingo (4) | Fixed template |

### Multi-Agent Setup

The system supports a planner + helper agent pair. See `peer/PROTOCOL.md` for details.

## Customization

### Adding Block Types

Edit `skills/schedule-builder/templates/block_types.json`.

### Changing the Timezone

Update `LOCAL_TZ` in:
- `skills/gcal-api/scripts/gcal_ops.py`
- `skills/schedule-builder/scripts/build_blocks.py`
- `skills/planner-commands/scripts/planner_ops.py`

### Fixed Events

Edit `FIXED_KEYWORDS` in `build_blocks.py` and `planner_ops.py`.

## Differences from Google Calendar Version

This is the Apple Calendar (CalDAV) variant of [day-planner-agent](https://github.com/upfrontops/day-planner-agent). Key differences:

| | Google Calendar | Apple Calendar (CalDAV) |
|---|---|---|
| **Auth** | OAuth 2.0 + token refresh | App-specific password |
| **Protocol** | Google REST API | CalDAV (open standard) |
| **Dependencies** | `google-auth`, `google-api-python-client` | `caldav`, `icalendar` |
| **Setup** | OAuth flow (browser redirect) | Credentials JSON |
| **Providers** | Google only | iCloud, Fastmail, Nextcloud, any CalDAV |
| **Colors** | Google colorId (1-11) | Apple hex colors (mapped to Google IDs) |
| **Event IDs** | Google event ID | iCal UID |

The downstream API is identical -- `get_service()`, `list_events()`, `create_event()`, `safe_update_event()`, `safe_delete_event()` all have the same signatures. All other skills (schedule-builder, planner-commands, calendar-app) work unchanged.

## Requirements

- Python 3.11+
- Claude Code CLI
- A CalDAV calendar provider (iCloud, Fastmail, Nextcloud, etc.)
- Flask (for dashboard): `pip install flask`
- CalDAV deps: auto-installed on first run

## License

MIT
