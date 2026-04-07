#!/usr/bin/env python3
"""
Driving Directions via OpenWebNinja API (Google Maps data).
RATE LIMIT: 50 calls/month. Use sparingly.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.parse

API_BASE = "https://api.openwebninja.com/driving-directions/get-directions"


def load_env():
    """Load .env from day-planner root."""
    for env_path in [
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"),
        os.path.join(os.getcwd(), ".env"),
    ]:
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, val = line.split("=", 1)
                        os.environ.setdefault(key.strip(), val.strip())
            break


def api_call(params, api_key):
    """Call API via curl (urllib capitalizes headers, breaking AWS API Gateway)."""
    url = f"{API_BASE}?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}"
    result = subprocess.run(
        ["curl", "-s", "--max-time", "15", url, "--header", f"x-api-key: {api_key}"],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError(f"curl failed: {result.stderr}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Invalid JSON: {result.stdout[:300]}")


def format_duration(seconds):
    total_min = round(seconds / 60)
    if total_min < 60:
        return f"{total_min} min"
    hours = total_min // 60
    mins = total_min % 60
    return f"{hours}h {mins}min" if mins else f"{hours}h"


def get_directions(origin, destination, departure_time=None, arrival_time=None, avoid=None):
    load_env()
    api_key = os.environ.get("OPENWEBNINJA_API_KEY")
    if not api_key:
        raise RuntimeError("OPENWEBNINJA_API_KEY not set")

    params = {
        "origin": origin,
        "destination": destination,
        "distance_units": "mi",
        "country": "US",
        "language": "EN",
    }
    if arrival_time:
        params["arrival_time"] = arrival_time
    elif departure_time:
        params["departure_time"] = departure_time
    else:
        params["departure_time"] = int(time.time())
    if avoid:
        params["avoid_routes"] = avoid

    data = api_call(params, api_key)

    if data.get("status") != "OK":
        err = data.get("error", {})
        raise RuntimeError(f"API error: {err.get('message', 'Unknown')} (code {err.get('code', '?')})")

    routes = data.get("data", {}).get("best_routes", [])
    if not routes:
        raise RuntimeError("No routes returned")

    best = routes[0]
    result = {
        "route_name": best.get("route_name", ""),
        "duration_seconds": best["duration_seconds"],
        "duration_formatted": best.get("duration_label", format_duration(best["duration_seconds"])),
        "duration_minutes": round(best["duration_seconds"] / 60),
        "min_duration_seconds": best.get("min_duration_seconds"),
        "max_duration_seconds": best.get("max_duration_seconds"),
        "distance_meters": best["distance_meters"],
        "distance_label": best.get("distance_label", ""),
        "highlights": best.get("highlights", []),
        "source": "OpenWebNinja (Google Maps)",
    }

    if len(routes) > 1:
        result["alternatives"] = [
            {
                "route_name": alt.get("route_name", ""),
                "duration_seconds": alt["duration_seconds"],
                "duration_formatted": alt.get("duration_label", format_duration(alt["duration_seconds"])),
                "distance_label": alt.get("distance_label", ""),
                "highlights": alt.get("highlights", []),
            }
            for alt in routes[1:]
        ]

    return result


def main():
    parser = argparse.ArgumentParser(description="Driving directions (50 calls/month limit)")
    parser.add_argument("origin", help="Origin address or lat,lon")
    parser.add_argument("destination", help="Destination address or lat,lon")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--depart", type=int, default=None, help="Departure unix timestamp")
    parser.add_argument("--arrive", type=int, default=None, help="Arrival unix timestamp")
    parser.add_argument("--avoid", type=str, default=None, help="Avoid: tolls,highways,ferries")
    args = parser.parse_args()

    try:
        result = get_directions(args.origin, args.destination,
                                departure_time=args.depart,
                                arrival_time=args.arrive,
                                avoid=args.avoid)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Route:       {result['route_name']}")
        print(f"Drive time:  {result['duration_formatted']} ({result['duration_minutes']} min)")
        print(f"Distance:    {result['distance_label']}")
        if result.get("min_duration_seconds") and result.get("max_duration_seconds"):
            print(f"Range:       {format_duration(result['min_duration_seconds'])} - {format_duration(result['max_duration_seconds'])}")
        if result.get("highlights"):
            print(f"Note:        {'; '.join(result['highlights'])}")
        print(f"Source:      {result['source']}")
        if result.get("alternatives"):
            print(f"\nAlternative routes:")
            for alt in result["alternatives"]:
                print(f"  {alt['route_name']}: {alt['duration_formatted']} / {alt['distance_label']}")

    return result


if __name__ == "__main__":
    main()
