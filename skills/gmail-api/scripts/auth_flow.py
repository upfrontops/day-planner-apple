#!/usr/bin/env python3
"""
OAuth flow for Gmail API — multi-account, headless server compatible.
Reuses the same Google Cloud project credentials as gcal-api.

Usage:
  python3 auth_flow.py                    # Authenticate default account
  python3 auth_flow.py --account work     # Authenticate named account
  python3 auth_flow.py --account personal # Another named account
  python3 auth_flow.py --list             # List authenticated accounts

Portable: discovers credential/token files relative to this script's directory.
"""

import json
import os
import subprocess
import sys
import urllib.parse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)

CREDS_FILE = os.path.join(SKILL_DIR, "assets", "oauth_credentials.json")
TOKENS_DIR = os.path.join(SKILL_DIR, "assets", "tokens")
REQUIREMENTS_FILE = os.path.join(SKILL_DIR, "requirements.txt")

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.labels",
]


def _ensure_deps():
    """Auto-install dependencies from requirements.txt if missing."""
    try:
        import google_auth_oauthlib.flow  # noqa: F401
    except ImportError:
        print("Installing Gmail API dependencies...")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-q", "-r", REQUIREMENTS_FILE],
            stdout=subprocess.DEVNULL,
        )


def _token_path(account="default"):
    return os.path.join(TOKENS_DIR, f"{account}.json")


def list_accounts():
    """List all authenticated accounts."""
    if not os.path.isdir(TOKENS_DIR):
        print("No accounts authenticated yet.")
        return
    tokens = [f[:-5] for f in os.listdir(TOKENS_DIR) if f.endswith(".json")]
    if not tokens:
        print("No accounts authenticated yet.")
        return
    # Load config to find default
    config_file = os.path.join(SKILL_DIR, "assets", "config.json")
    default = "default"
    if os.path.exists(config_file):
        with open(config_file) as f:
            default = json.load(f).get("default_account", "default")
    for name in sorted(tokens):
        marker = " (default)" if name == default else ""
        print(f"  {name}{marker}")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Gmail OAuth authentication")
    parser.add_argument("--account", default="default",
                        help="Account name (default: 'default')")
    parser.add_argument("--list", action="store_true",
                        help="List authenticated accounts")
    args = parser.parse_args()

    if args.list:
        list_accounts()
        return

    if not os.path.exists(CREDS_FILE):
        print(f"ERROR: OAuth credentials not found at {CREDS_FILE}")
        print("Copy oauth_credentials.json from gcal-api or create new ones.")
        print("Also ensure the Gmail API is enabled in your Google Cloud project.")
        sys.exit(1)

    _ensure_deps()
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(CREDS_FILE, SCOPES)
    flow.redirect_uri = "http://localhost"

    auth_url, _ = flow.authorization_url(access_type="offline", prompt="consent")

    print(f"\n=== Authenticating account: {args.account} ===\n")
    print("=== STEP 1: Open this URL in your browser ===\n")
    print(auth_url)
    print("\n=== STEP 2: Authorize, then copy the FULL URL from your browser's address bar ===")
    print("(It will redirect to http://localhost/?code=... — the page won't load, that's fine)")
    print("=== Paste the full redirect URL here ===\n")

    redirect_url = input("URL: ").strip()

    parsed = urllib.parse.urlparse(redirect_url)
    params = urllib.parse.parse_qs(parsed.query)

    if "code" in params:
        code = params["code"][0]
    elif redirect_url.startswith("4/"):
        code = redirect_url
    else:
        print(f"ERROR: Could not find 'code' parameter in: {redirect_url}")
        sys.exit(1)

    flow.fetch_token(code=code)
    creds = flow.credentials

    token_file = _token_path(args.account)
    os.makedirs(TOKENS_DIR, exist_ok=True)
    with open(token_file, "w") as f:
        json.dump({
            "token": creds.token,
            "refresh_token": creds.refresh_token,
            "token_uri": creds.token_uri,
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "scopes": list(creds.scopes) if creds.scopes else SCOPES,
        }, f)

    print(f"\nToken saved to {token_file}")
    print(f"Gmail API ready for account '{args.account}'!")


if __name__ == "__main__":
    main()
