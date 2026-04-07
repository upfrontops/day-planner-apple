---
name: driving-directions
description: Get driving directions, drive time, and distance between locations using OpenWebNinja Driving Directions API (Google Maps data). This skill should be used when the user asks for drive time, route planning, how long a drive takes, when to leave, or directions between locations. Trigger phrases include "drive time", "how long to drive", "directions to", "route to", "when should I leave", "driving directions", "ETA", "how far is".
---

# Driving Directions API

## Overview

Uses the OpenWebNinja Driving Directions API (powered by Google Maps) to get real-time driving routes with traffic, duration ranges, and alternatives.

**RATE LIMIT: 50 API calls/month.** Use sparingly -- only for actual route planning, not testing.

## API Details

- **Endpoint:** `GET https://api.openwebninja.com/driving-directions/get-directions`
- **Auth:** `x-api-key` header (key in `.env` as `OPENWEBNINJA_API_KEY`)
- **IMPORTANT:** Python urllib capitalizes headers which breaks this API. Always use `subprocess` + `curl`.

## Parameters

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| origin | string | yes | Address or lat,lon |
| destination | string | yes | Address or lat,lon |
| departure_time | unix timestamp | no | Omit if using arrival_time. Do NOT send 0. |
| arrival_time | unix timestamp | no | Omit if using departure_time |
| distance_units | string | no | auto/km/mi (default: auto) |
| avoid_routes | string | no | Comma list: tolls,highways,ferries |

## Usage

```bash
# Basic: leave now
python3 ${CLAUDE_SKILL_DIR}/scripts/directions.py "San Francisco, CA" "Los Angeles, CA"

# Arrive by a specific time
ARRIVE=$(date -d "today 17:00" +%s)
python3 ${CLAUDE_SKILL_DIR}/scripts/directions.py --arrive "$ARRIVE" "San Francisco, CA" "Los Angeles, CA"

# Depart at specific time, avoid tolls
DEPART=$(date -d "today 15:00" +%s)
python3 ${CLAUDE_SKILL_DIR}/scripts/directions.py --depart "$DEPART" --avoid tolls "Chicago, IL" "Detroit, MI"

# JSON output for programmatic use
python3 ${CLAUDE_SKILL_DIR}/scripts/directions.py --json "Boston, MA" "New York, NY"
```

## Response Fields

- `route_name` -- highway name (e.g. "I-95 S")
- `duration_seconds` / `duration_label` -- estimated drive time
- `min_duration_seconds` / `max_duration_seconds` -- range
- `distance_meters` / `distance_label` -- distance
- `highlights` -- traffic notes
- `alternatives` -- other route options
