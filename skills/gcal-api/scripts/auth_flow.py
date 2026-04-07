#!/usr/bin/env python3
"""
Credential setup for Apple Calendar (CalDAV).
Creates the credentials.json file needed by gcal_ops.py.

Usage:
  python3 auth_flow.py                    # Interactive setup
  python3 auth_flow.py --test             # Test connection
  python3 auth_flow.py --list-calendars   # List available calendars
"""

import json
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
CREDS_FILE = os.path.join(SKILL_DIR, "assets", "credentials.json")
REQUIREMENTS_FILE = os.path.join(SKILL_DIR, "requirements.txt")

PROVIDERS = {
    "1": ("iCloud", "https://caldav.icloud.com"),
    "2": ("Fastmail", "https://caldav.fastmail.com/dav/calendars/user/{username}/"),
    "3": ("Nextcloud", ""),
    "4": ("Other CalDAV", ""),
}


def _ensure_deps():
    try:
        import caldav  # noqa: F401
    except ImportError:
        print("Installing CalDAV dependencies...")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-q", "-r", REQUIREMENTS_FILE],
            stdout=subprocess.DEVNULL,
        )


def _test_connection(creds):
    """Test CalDAV connection and list calendars."""
    _ensure_deps()
    import caldav

    try:
        client = caldav.DAVClient(
            url=creds["caldav_url"],
            username=creds["username"],
            password=creds["password"],
        )
        principal = client.principal()
        calendars = principal.calendars()

        if not calendars:
            print("Connected, but no calendars found.")
            return False

        print(f"\nConnected! Found {len(calendars)} calendar(s):")
        for cal in calendars:
            print(f"  - {cal.name}")
        return True

    except Exception as e:
        print(f"\nConnection failed: {e}")
        return False


def setup_interactive():
    """Interactive credential setup."""
    print("\n=== Apple Calendar (CalDAV) Setup ===\n")
    print("Choose your calendar provider:")
    for key, (name, _) in PROVIDERS.items():
        print(f"  {key}. {name}")

    choice = input("\nProvider [1]: ").strip() or "1"
    provider_name, default_url = PROVIDERS.get(choice, PROVIDERS["4"])

    if choice == "1":
        print(f"\n--- {provider_name} Setup ---")
        print("You need an App-Specific Password:")
        print("1. Go to https://appleid.apple.com/account/manage")
        print("2. Sign in > App-Specific Passwords > Generate")
        print("3. Name it 'Day Planner' and copy the password\n")
        caldav_url = "https://caldav.icloud.com"
        username = input("Apple ID (email): ").strip()
        password = input("App-Specific Password: ").strip()
    elif choice == "2":
        print(f"\n--- {provider_name} Setup ---")
        username = input("Fastmail email: ").strip()
        password = input("App password: ").strip()
        caldav_url = f"https://caldav.fastmail.com/dav/calendars/user/{username}/"
    elif choice == "3":
        print(f"\n--- {provider_name} Setup ---")
        server = input("Nextcloud server URL (e.g. https://cloud.example.com): ").strip().rstrip("/")
        username = input("Username: ").strip()
        password = input("Password or app token: ").strip()
        caldav_url = f"{server}/remote.php/dav/calendars/{username}/"
    else:
        caldav_url = input("CalDAV URL: ").strip()
        username = input("Username: ").strip()
        password = input("Password: ").strip()

    creds = {
        "caldav_url": caldav_url,
        "username": username,
        "password": password,
        "calendar_name": "Calendar",
    }

    print("\nTesting connection...")
    if _test_connection(creds):
        # Ask which calendar to use
        _ensure_deps()
        import caldav
        client = caldav.DAVClient(url=caldav_url, username=username, password=password)
        calendars = client.principal().calendars()
        if len(calendars) > 1:
            print("\nWhich calendar should the planner use?")
            for i, cal in enumerate(calendars, 1):
                print(f"  {i}. {cal.name}")
            idx = input(f"Choice [1]: ").strip() or "1"
            creds["calendar_name"] = calendars[int(idx) - 1].name
        elif calendars:
            creds["calendar_name"] = calendars[0].name

        os.makedirs(os.path.dirname(CREDS_FILE), exist_ok=True)
        with open(CREDS_FILE, "w") as f:
            json.dump(creds, f, indent=2)
        print(f"\nCredentials saved to {CREDS_FILE}")
        print(f"Using calendar: {creds['calendar_name']}")
        print("Apple Calendar API is ready!")
    else:
        print("\nSetup failed. Check your credentials and try again.")
        sys.exit(1)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Apple Calendar (CalDAV) setup")
    parser.add_argument("--test", action="store_true", help="Test existing connection")
    parser.add_argument("--list-calendars", action="store_true", help="List available calendars")
    args = parser.parse_args()

    if args.test or args.list_calendars:
        if not os.path.exists(CREDS_FILE):
            print(f"No credentials found at {CREDS_FILE}. Run without flags to set up.")
            sys.exit(1)
        with open(CREDS_FILE) as f:
            creds = json.load(f)
        _test_connection(creds)
    else:
        setup_interactive()


if __name__ == "__main__":
    main()
