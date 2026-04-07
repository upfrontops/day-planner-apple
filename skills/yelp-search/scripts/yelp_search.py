#!/usr/bin/env python3
"""
Yelp Business Search via OpenWebNinja API.
RATE LIMIT: 50 calls/month. Use sparingly.
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.parse

API_BASE = "https://api.openwebninja.com/yelp-business-data/business-search"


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


def search_businesses(query, location, sort_by=None, limit=5):
    load_env()
    api_key = os.environ.get("OPENWEBNINJA_API_KEY")
    if not api_key:
        raise RuntimeError("OPENWEBNINJA_API_KEY not set")

    params = {
        "query": query,
        "location": location,
        "limit": limit,
    }
    if sort_by:
        params["sort_by"] = sort_by

    data = api_call(params, api_key)

    if data.get("status") != "OK":
        err = data.get("error", {})
        raise RuntimeError(f"API error: {err.get('message', 'Unknown')} (code {err.get('code', '?')})")

    return data.get("data", {})


def main():
    parser = argparse.ArgumentParser(description="Yelp business search (50 calls/month limit)")
    parser.add_argument("query", help="Search term (e.g. 'pizza', 'chipotle')")
    parser.add_argument("location", help="City or address")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--sort", type=str, default=None, help="Sort: rating, review_count, distance")
    parser.add_argument("--limit", type=int, default=5, help="Max results (default 5)")
    args = parser.parse_args()

    try:
        data = search_businesses(args.query, args.location, sort_by=args.sort, limit=args.limit)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(data, indent=2))
    else:
        businesses = data.get("business_list", data.get("businesses", []))
        if not businesses:
            print("No results found.")
            return

        for i, biz in enumerate(businesses, 1):
            name = biz.get("name", "Unknown")
            rating = biz.get("rating", "?")
            reviews = biz.get("review_count", "?")
            address = biz.get("address", biz.get("location", {}).get("address1", ""))
            phone = biz.get("phone", "")
            price = biz.get("price", "")
            print(f"\n{i}. {name} {'(' + price + ')' if price else ''}")
            print(f"   Rating: {rating}/5 ({reviews} reviews)")
            if address:
                print(f"   Address: {address}")
            if phone:
                print(f"   Phone: {phone}")


if __name__ == "__main__":
    main()
