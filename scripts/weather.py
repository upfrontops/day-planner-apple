#!/usr/bin/env python3
"""
Weather check for walk/outdoor activity planning.
Uses NWS API (free, no key needed) + sunrise-sunset.org.
Reports hourly conditions: temp, wind, precip, walk rating.

Usage:
    python3 scripts/weather.py                           # Default location
    python3 scripts/weather.py --lat 40.50 --lon -74.45  # Custom location
    python3 scripts/weather.py --hours 8                 # Next 8 hours
    python3 scripts/weather.py --json                    # JSON output
"""

import argparse
import json
import sys
import urllib.request
from datetime import datetime, timezone, timedelta

EDT = timezone(timedelta(hours=-4))
EST = timezone(timedelta(hours=-5))
LOCAL_TZ = EDT  # Adjust for your timezone

# Default location -- change to your coordinates
DEFAULT_LAT = 40.7128
DEFAULT_LON = -74.0060

USER_AGENT = "day-planner/1.0 (weather check for activity planning)"


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def get_forecast(lat, lon, hours=14):
    points = fetch_json(f"https://api.weather.gov/points/{lat},{lon}")
    hourly_url = points["properties"]["forecastHourly"]
    forecast = fetch_json(hourly_url)
    periods = forecast["properties"]["periods"][:hours]

    results = []
    for p in periods:
        precip = (p.get("probabilityOfPrecipitation") or {}).get("value", 0) or 0
        results.append({
            "time": p["startTime"],
            "hour": p["startTime"][11:16],
            "temp_f": p["temperature"],
            "wind": p["windSpeed"],
            "wind_direction": p["windDirection"],
            "precip_pct": precip,
            "conditions": p["shortForecast"],
            "detailed": p["detailedForecast"],
        })
    return results


def get_sun_times(lat, lon, date_str):
    url = f"https://api.sunrise-sunset.org/json?lat={lat}&lng={lon}&date={date_str}&formatted=0"
    data = fetch_json(url)
    r = data["results"]

    def to_local(iso_str):
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(LOCAL_TZ)

    return {
        "sunrise": to_local(r["sunrise"]).strftime("%I:%M %p"),
        "sunset": to_local(r["sunset"]).strftime("%I:%M %p"),
    }


def rate_walk_conditions(temp_f, wind_str, precip_pct, conditions):
    """Rate conditions for outdoor activity: GREAT, GOOD, OK, BAD."""
    wind_mph = int("".join(c for c in wind_str.split()[0] if c.isdigit()) or "0")

    score = 100
    reasons = []

    if temp_f < 25 or temp_f > 95:
        score -= 60
        reasons.append(f"extreme temp ({temp_f}F)")
    elif temp_f < 35 or temp_f > 88:
        score -= 30
        reasons.append(f"uncomfortable temp ({temp_f}F)")
    elif temp_f < 45:
        score -= 10
        reasons.append("chilly")

    if precip_pct >= 50:
        score -= 50
        reasons.append(f"rain likely ({precip_pct}%)")
    elif precip_pct >= 25:
        score -= 25
        reasons.append(f"rain possible ({precip_pct}%)")

    if wind_mph >= 25:
        score -= 30
        reasons.append(f"very windy ({wind_str})")
    elif wind_mph >= 15:
        score -= 15
        reasons.append(f"breezy ({wind_str})")

    lower = conditions.lower()
    if any(w in lower for w in ["thunderstorm", "ice", "sleet", "blizzard"]):
        score -= 60
        reasons.append(conditions)
    elif "rain" in lower or "showers" in lower:
        score -= 20

    if score >= 80:
        rating = "GREAT"
    elif score >= 60:
        rating = "GOOD"
    elif score >= 40:
        rating = "OK"
    else:
        rating = "BAD"

    return rating, reasons


def suggest_walk_windows(forecast):
    """Find the 3 best outdoor activity windows from forecast data."""
    rated = []
    for p in forecast:
        rating, reasons = rate_walk_conditions(
            p["temp_f"], p["wind"], p["precip_pct"], p["conditions"]
        )
        rated.append({**p, "rating": rating, "reasons": reasons})

    order = {"GREAT": 0, "GOOD": 1, "OK": 2, "BAD": 3}
    rated.sort(key=lambda x: (order[x["rating"]], x["hour"]))

    picks = []
    for r in rated:
        hour = int(r["hour"][:2])
        if all(abs(hour - int(p["hour"][:2])) >= 2 for p in picks):
            picks.append(r)
        if len(picks) == 3:
            break

    picks.sort(key=lambda x: x["hour"])
    return picks, rated


def main():
    parser = argparse.ArgumentParser(description="Weather check for activity planning")
    parser.add_argument("--lat", type=float, default=DEFAULT_LAT)
    parser.add_argument("--lon", type=float, default=DEFAULT_LON)
    parser.add_argument("--hours", type=int, default=14)
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    today = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")

    try:
        forecast = get_forecast(args.lat, args.lon, args.hours)
        sun = get_sun_times(args.lat, args.lon, today)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    walk_picks, all_rated = suggest_walk_windows(forecast)

    if args.json:
        print(json.dumps({
            "sun": sun,
            "forecast": all_rated,
            "suggested_walks": walk_picks,
        }, indent=2))
        return

    print(f"  Sunrise: {sun['sunrise']}  |  Sunset: {sun['sunset']}")
    print()
    print(f"  {'Time':<6} {'Temp':<7} {'Wind':<12} {'Precip':<8} {'Rating':<6} Conditions")
    print(f"  {'_'*70}")

    for r in all_rated:
        marker = " << WALK" if r in walk_picks else ""
        print(
            f"  {r['hour']:<6} {r['temp_f']:>3}F    {r['wind']:<12} {r['precip_pct']:>3}%     "
            f"{r['rating']:<6} {r['conditions']}{marker}"
        )

    print()
    print("  SUGGESTED OUTDOOR WINDOWS:")
    for i, w in enumerate(walk_picks, 1):
        notes = ", ".join(w["reasons"]) if w["reasons"] else "ideal conditions"
        print(f"    #{i}: {w['hour']} -- {w['temp_f']}F, {w['conditions']} ({w['rating']}) -- {notes}")


if __name__ == "__main__":
    main()
