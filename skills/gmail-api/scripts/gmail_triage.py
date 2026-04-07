#!/usr/bin/env python3
"""
AI-powered email triage — supports Claude Code (in-context) or OpenRouter.

Usage:
  python3 gmail_triage.py [--account NAME] [--max N] [--provider claude-code|openrouter]
  python3 gmail_triage.py --all-accounts [--max N] [--provider claude-code|openrouter]

Providers:
  claude-code (default): Outputs structured email data for Claude to triage in-context.
                          No API cost beyond the current Claude Code session.
  openrouter:            Calls OpenRouter API to categorize emails autonomously.
                          Requires OPENROUTER_API_KEY env var (or configured in config.json).
"""

import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
CONFIG_FILE = os.path.join(SKILL_DIR, "assets", "config.json")
TOKENS_DIR = os.path.join(SKILL_DIR, "assets", "tokens")

# Import from sibling module
sys.path.insert(0, SCRIPT_DIR)
from gmail_ops import get_service, list_messages, list_accounts, unread_count


TRIAGE_SYSTEM_PROMPT = """You are an email triage assistant. Categorize each email into one of these buckets:

1. URGENT — Needs immediate response (client emergencies, time-sensitive deals, payment issues)
2. ACTION — Requires a response or action but not urgent (meeting requests, proposals, follow-ups)
3. REVIEW — Read but no response needed (newsletters worth reading, reports, updates)
4. ARCHIVE — Safe to archive without reading (marketing, automated notifications, spam-adjacent)

For each email, output:
- Category (URGENT/ACTION/REVIEW/ARCHIVE)
- One-line summary of what it's about
- Suggested action (reply, schedule, delegate, archive, etc.)

Group by category, URGENT first."""


def _load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    return {"default_account": "default", "ai": {"provider": "claude-code"}}


def _fetch_triage_data(account=None, max_results=30):
    """Fetch unread emails for triage."""
    service = get_service(account)
    counts = unread_count(service=service)
    msgs = list_messages(service=service, unread_only=True, max_results=max_results)
    return {
        "account": account or _load_config().get("default_account", "default"),
        "unread_count": counts["unread"],
        "total_count": counts["total"],
        "messages": msgs,
    }


def triage_claude_code(data):
    """Output structured data for Claude to triage in-context."""
    acct = data["account"]
    print(f"\n{'='*72}")
    print(f"INBOX TRIAGE — Account: {acct}")
    print(f"Unread: {data['unread_count']} | Total: {data['total_count']}")
    print(f"{'='*72}\n")

    if not data["messages"]:
        print("No unread messages. Inbox zero!")
        return

    for i, msg in enumerate(data["messages"], 1):
        starred = " [STARRED]" if msg.get("starred") else ""
        print(f"--- [{i}] ID: {msg['id']} ---")
        print(f"  From:    {msg['from']}")
        print(f"  Subject: {msg['subject']}")
        print(f"  Date:    {msg['date']}")
        print(f"  Preview: {msg['snippet'][:200]}{starred}")
        print()

    print(f"{'='*72}")
    print("TRIAGE INSTRUCTIONS: Categorize each email as URGENT / ACTION / REVIEW / ARCHIVE")
    print("Then suggest batch operations (mark-read, archive, star, label).")
    print(f"{'='*72}\n")


def triage_openrouter(data, model=None, api_key=None):
    """Call OpenRouter to categorize emails."""
    import requests

    config = _load_config()
    ai_config = config.get("ai", {})

    if not model:
        model = ai_config.get("openrouter_model", "anthropic/claude-sonnet-4")
    if not api_key:
        key_env = ai_config.get("openrouter_api_key_env", "OPENROUTER_API_KEY")
        api_key = os.environ.get(key_env)

    if not api_key:
        print("ERROR: No OpenRouter API key found.", file=sys.stderr)
        print(f"Set the {ai_config.get('openrouter_api_key_env', 'OPENROUTER_API_KEY')} "
              "environment variable or configure in config.json.", file=sys.stderr)
        sys.exit(1)

    # Build email summaries for the model
    email_text = []
    for i, msg in enumerate(data["messages"], 1):
        email_text.append(
            f"[{i}] From: {msg['from']}\n"
            f"    Subject: {msg['subject']}\n"
            f"    Date: {msg['date']}\n"
            f"    Preview: {msg['snippet'][:300]}\n"
        )

    user_prompt = (
        f"Account: {data['account']}\n"
        f"Unread: {data['unread_count']} | Showing: {len(data['messages'])}\n\n"
        + "\n".join(email_text)
    )

    print(f"Triaging {len(data['messages'])} emails via OpenRouter ({model})...\n",
          file=sys.stderr)

    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": TRIAGE_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": 2000,
        },
        timeout=60,
    )

    if resp.status_code != 200:
        print(f"ERROR: OpenRouter returned {resp.status_code}: {resp.text}", file=sys.stderr)
        sys.exit(1)

    result = resp.json()
    content = result["choices"][0]["message"]["content"]

    print(f"\n{'='*72}")
    print(f"TRIAGE RESULTS — Account: {data['account']} (via {model})")
    print(f"{'='*72}\n")
    print(content)
    print(f"\n{'='*72}")
    usage = result.get("usage", {})
    if usage:
        print(f"Tokens: {usage.get('prompt_tokens', '?')} in / "
              f"{usage.get('completion_tokens', '?')} out")
    print(f"{'='*72}\n")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="AI email triage")
    parser.add_argument("--account", "-a", default=None, help="Account name")
    parser.add_argument("--all-accounts", action="store_true",
                        help="Triage all authenticated accounts")
    parser.add_argument("--max", type=int, default=30, help="Max emails to triage")
    parser.add_argument("--provider", choices=["claude-code", "openrouter"],
                        default=None, help="AI provider (overrides config)")
    parser.add_argument("--model", default=None,
                        help="OpenRouter model (overrides config)")
    args = parser.parse_args()

    config = _load_config()
    provider = args.provider or config.get("ai", {}).get("provider", "claude-code")

    accounts_to_triage = []
    if args.all_accounts:
        accts = list_accounts()
        if not accts:
            print("No accounts authenticated.", file=sys.stderr)
            sys.exit(1)
        accounts_to_triage = [a["name"] for a in accts]
    else:
        accounts_to_triage = [args.account]

    for acct in accounts_to_triage:
        data = _fetch_triage_data(account=acct, max_results=args.max)
        if provider == "claude-code":
            triage_claude_code(data)
        else:
            triage_openrouter(data, model=args.model)


if __name__ == "__main__":
    main()
