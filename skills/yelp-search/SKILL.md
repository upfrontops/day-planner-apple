---
name: yelp-search
description: Search for businesses, restaurants, and services using OpenWebNinja Yelp Business Data API. This skill should be used when the user asks to find restaurants, food, coffee shops, businesses, services, or any local search. Trigger phrases include "find food", "restaurants near", "yelp search", "find a place to eat", "coffee near", "business search", "find nearby", "order food", "where to eat", "food along route".
---

# Yelp Business Search API

## Overview

Uses the OpenWebNinja Yelp Business Data API to search for businesses by query and location.

**RATE LIMIT: 50 API calls/month.** Use sparingly.

## API Details

- **Endpoint:** `GET https://api.openwebninja.com/yelp-business-data/business-search`
- **Auth:** `x-api-key` header (key in `.env` as `OPENWEBNINJA_API_KEY`)
- **IMPORTANT:** Python urllib capitalizes headers which breaks this API. Always use `subprocess` + `curl`.

## Parameters

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| query | string | yes | Search term (e.g. "fast casual", "pizza") |
| location | string | yes | City/address |
| sort_by | string | no | rating, review_count, distance |
| limit | number | no | Max results (default 5) |

## Usage

```bash
# Find food near a location
python3 ${CLAUDE_SKILL_DIR}/scripts/yelp_search.py "fast casual" "Austin, TX"

# Find specific chain
python3 ${CLAUDE_SKILL_DIR}/scripts/yelp_search.py "chipotle" "Denver, CO"

# JSON output
python3 ${CLAUDE_SKILL_DIR}/scripts/yelp_search.py --json "pizza" "Portland, OR"

# Sort by rating
python3 ${CLAUDE_SKILL_DIR}/scripts/yelp_search.py --sort rating "tacos" "San Diego, CA"
```

## Notes
- Great for finding food stops along a route (pair with driving-directions skill)
