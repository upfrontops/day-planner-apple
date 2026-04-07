#!/usr/bin/env python3
"""
Portable Gmail operations library — multi-account, CLI + importable.
All paths are relative to the skill directory (parent of scripts/).

CLI Usage:
  python3 gmail_ops.py list [--account NAME] [--unread] [--label LABEL] [--max N] [--days N]
  python3 gmail_ops.py read <message_id> [--account NAME] [--raw]
  python3 gmail_ops.py search <query> [--account NAME] [--max N]
  python3 gmail_ops.py mark-read <message_id> [<msg_id2> ...] [--account NAME]
  python3 gmail_ops.py mark-unread <message_id> [<msg_id2> ...] [--account NAME]
  python3 gmail_ops.py archive <message_id> [<msg_id2> ...] [--account NAME]
  python3 gmail_ops.py trash <message_id> [<msg_id2> ...] [--account NAME]
  python3 gmail_ops.py star <message_id> [<msg_id2> ...] [--account NAME]
  python3 gmail_ops.py unstar <message_id> [<msg_id2> ...] [--account NAME]
  python3 gmail_ops.py label <message_id> <label_name> [--account NAME] [--remove]
  python3 gmail_ops.py labels [--account NAME]
  python3 gmail_ops.py accounts
  python3 gmail_ops.py unread-count [--account NAME]
  python3 gmail_ops.py threads [--account NAME] [--unread] [--max N]

Library Usage:
  from gmail_ops import get_service, list_messages, read_message, search_messages
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
TOKENS_DIR = os.path.join(SKILL_DIR, "assets", "tokens")
CONFIG_FILE = os.path.join(SKILL_DIR, "assets", "config.json")
REQUIREMENTS_FILE = os.path.join(SKILL_DIR, "requirements.txt")


def _ensure_deps():
    """Auto-install dependencies from requirements.txt if missing."""
    try:
        import google.oauth2.credentials  # noqa: F401
        import googleapiclient.discovery  # noqa: F401
    except ImportError:
        print("Installing Gmail API dependencies...", file=sys.stderr)
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-q", "-r", REQUIREMENTS_FILE],
            stdout=subprocess.DEVNULL,
        )


def _load_config():
    """Load skill configuration."""
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    return {"default_account": "default", "ai": {"provider": "claude-code"}}


def _resolve_account(account=None):
    """Resolve account name — use explicit, then config default, then 'default'."""
    if account:
        return account
    config = _load_config()
    return config.get("default_account", "default")


def _token_path(account):
    return os.path.join(TOKENS_DIR, f"{account}.json")


def _is_imap_account(account=None):
    """Check if account uses app_password (IMAP) auth."""
    account = _resolve_account(account)
    token_file = _token_path(account)
    if not os.path.exists(token_file):
        return False
    with open(token_file) as f:
        token_data = json.load(f)
    return token_data.get("auth_method") == "app_password"


def _get_imap_module():
    """Lazy-import the IMAP backend."""
    from gmail_imap import (  # noqa: F401
        list_messages as imap_list, read_message as imap_read,
        search_messages as imap_search, mark_read as imap_mark_read,
        mark_unread as imap_mark_unread, archive_message as imap_archive,
        trash_message as imap_trash, star_message as imap_star,
        unstar_message as imap_unstar, list_labels as imap_labels,
        unread_count as imap_unread_count, add_label as imap_add_label,
        remove_label as imap_remove_label,
    )
    import gmail_imap
    return gmail_imap


# ── Service Construction ─────────────────────────────────────────────────────


def get_service(account=None):
    """Build Gmail API service from stored token. Auto-refreshes if expired."""
    _ensure_deps()
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    account = _resolve_account(account)
    token_file = _token_path(account)

    if not os.path.exists(token_file):
        print(f"ERROR: No token for account '{account}' at {token_file}", file=sys.stderr)
        print("Run auth_flow.py --account %s first." % account, file=sys.stderr)
        sys.exit(1)

    with open(token_file) as f:
        token_data = json.load(f)

    creds = Credentials(
        token=token_data["token"],
        refresh_token=token_data["refresh_token"],
        token_uri=token_data["token_uri"],
        client_id=token_data["client_id"],
        client_secret=token_data["client_secret"],
    )

    if creds.expired or not creds.valid:
        creds.refresh(Request())
        with open(token_file, "w") as f:
            json.dump({
                "token": creds.token,
                "refresh_token": creds.refresh_token,
                "token_uri": creds.token_uri,
                "client_id": creds.client_id,
                "client_secret": creds.client_secret,
                "scopes": list(creds.scopes) if creds.scopes else [],
            }, f)

    return build("gmail", "v1", credentials=creds)


# ── Message Parsing ──────────────────────────────────────────────────────────


def _parse_headers(headers):
    """Extract common headers into a dict."""
    result = {}
    for h in headers:
        name = h["name"].lower()
        if name in ("from", "to", "subject", "date", "cc", "bcc", "reply-to"):
            result[name] = h["value"]
    return result


def _decode_body(data):
    """Decode base64url-encoded body data."""
    if not data:
        return ""
    padded = data + "=" * (4 - len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def _extract_text_body(payload):
    """Extract plain text body from message payload, handling multipart."""
    mime = payload.get("mimeType", "")

    # Direct text body
    if mime == "text/plain" and payload.get("body", {}).get("data"):
        return _decode_body(payload["body"]["data"])

    # Multipart — recurse into parts
    parts = payload.get("parts", [])
    for part in parts:
        part_mime = part.get("mimeType", "")
        if part_mime == "text/plain" and part.get("body", {}).get("data"):
            return _decode_body(part["body"]["data"])
        if part_mime.startswith("multipart/"):
            result = _extract_text_body(part)
            if result:
                return result

    # Fallback: try HTML
    for part in parts:
        if part.get("mimeType") == "text/html" and part.get("body", {}).get("data"):
            html = _decode_body(part["body"]["data"])
            # Strip HTML tags for readable text
            text = re.sub(r"<[^>]+>", " ", html)
            text = re.sub(r"\s+", " ", text).strip()
            return text

    # Last resort: try top-level body
    if payload.get("body", {}).get("data"):
        return _decode_body(payload["body"]["data"])

    return ""


def _has_attachments(payload):
    """Check if message has attachments."""
    parts = payload.get("parts", [])
    for part in parts:
        if part.get("filename"):
            return True
        if part.get("parts"):
            if _has_attachments(part):
                return True
    return False


def _get_attachment_names(payload):
    """Get list of attachment filenames."""
    names = []
    parts = payload.get("parts", [])
    for part in parts:
        if part.get("filename"):
            names.append(part["filename"])
        if part.get("parts"):
            names.extend(_get_attachment_names(part))
    return names


# ── Core Operations ──────────────────────────────────────────────────────────


def list_messages(service=None, account=None, query="", label="INBOX",
                  unread_only=False, max_results=20, days=None):
    """List messages matching criteria."""
    if service is None:
        service = get_service(account)

    q_parts = []
    if query:
        q_parts.append(query)
    if unread_only:
        q_parts.append("is:unread")
    if days:
        after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y/%m/%d")
        q_parts.append(f"after:{after}")

    kwargs = {
        "userId": "me",
        "maxResults": max_results,
    }
    if label:
        kwargs["labelIds"] = [label]
    if q_parts:
        kwargs["q"] = " ".join(q_parts)

    results = service.users().messages().list(**kwargs).execute()
    messages = results.get("messages", [])

    if not messages:
        return []

    # Fetch message details
    detailed = []
    for msg_stub in messages:
        msg = service.users().messages().get(
            userId="me", id=msg_stub["id"], format="metadata",
            metadataHeaders=["From", "To", "Subject", "Date"],
        ).execute()
        headers = _parse_headers(msg.get("payload", {}).get("headers", []))
        detailed.append({
            "id": msg["id"],
            "threadId": msg["threadId"],
            "snippet": msg.get("snippet", ""),
            "labels": msg.get("labelIds", []),
            "from": headers.get("from", ""),
            "to": headers.get("to", ""),
            "subject": headers.get("subject", "(no subject)"),
            "date": headers.get("date", ""),
            "unread": "UNREAD" in msg.get("labelIds", []),
            "starred": "STARRED" in msg.get("labelIds", []),
        })

    return detailed


def read_message(service=None, account=None, msg_id=None, raw=False):
    """Read a full message by ID."""
    if service is None:
        service = get_service(account)

    msg = service.users().messages().get(
        userId="me", id=msg_id, format="full",
    ).execute()

    headers = _parse_headers(msg.get("payload", {}).get("headers", []))
    body = _extract_text_body(msg.get("payload", {}))
    attachments = _get_attachment_names(msg.get("payload", {}))

    if raw:
        return msg

    return {
        "id": msg["id"],
        "threadId": msg["threadId"],
        "labels": msg.get("labelIds", []),
        "from": headers.get("from", ""),
        "to": headers.get("to", ""),
        "cc": headers.get("cc", ""),
        "subject": headers.get("subject", "(no subject)"),
        "date": headers.get("date", ""),
        "body": body,
        "snippet": msg.get("snippet", ""),
        "unread": "UNREAD" in msg.get("labelIds", []),
        "starred": "STARRED" in msg.get("labelIds", []),
        "has_attachments": bool(attachments),
        "attachments": attachments,
    }


def search_messages(service=None, account=None, query="", max_results=20):
    """Search messages using Gmail query syntax."""
    if service is None:
        service = get_service(account)
    return list_messages(service=service, query=query, label=None, max_results=max_results)


def modify_message(service=None, account=None, msg_id=None,
                   add_labels=None, remove_labels=None):
    """Modify message labels (add/remove)."""
    if service is None:
        service = get_service(account)

    body = {}
    if add_labels:
        body["addLabelIds"] = add_labels
    if remove_labels:
        body["removeLabelIds"] = remove_labels

    return service.users().messages().modify(
        userId="me", id=msg_id, body=body,
    ).execute()


def batch_modify(service=None, account=None, msg_ids=None,
                 add_labels=None, remove_labels=None):
    """Batch modify multiple messages."""
    if service is None:
        service = get_service(account)

    body = {"ids": msg_ids}
    if add_labels:
        body["addLabelIds"] = add_labels
    if remove_labels:
        body["removeLabelIds"] = remove_labels

    service.users().messages().batchModify(userId="me", body=body).execute()


def mark_read(service=None, account=None, msg_ids=None):
    """Mark messages as read."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    if service is None:
        service = get_service(account)
    batch_modify(service=service, msg_ids=msg_ids, remove_labels=["UNREAD"])


def mark_unread(service=None, account=None, msg_ids=None):
    """Mark messages as unread."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    if service is None:
        service = get_service(account)
    batch_modify(service=service, msg_ids=msg_ids, add_labels=["UNREAD"])


def archive_message(service=None, account=None, msg_ids=None):
    """Archive messages (remove from INBOX)."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    if service is None:
        service = get_service(account)
    batch_modify(service=service, msg_ids=msg_ids, remove_labels=["INBOX"])


def trash_message(service=None, account=None, msg_ids=None):
    """Move messages to trash."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    if service is None:
        service = get_service(account)
    for mid in msg_ids:
        service.users().messages().trash(userId="me", id=mid).execute()


def star_message(service=None, account=None, msg_ids=None):
    """Star messages."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    if service is None:
        service = get_service(account)
    batch_modify(service=service, msg_ids=msg_ids, add_labels=["STARRED"])


def unstar_message(service=None, account=None, msg_ids=None):
    """Remove star from messages."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    if service is None:
        service = get_service(account)
    batch_modify(service=service, msg_ids=msg_ids, remove_labels=["STARRED"])


def list_labels(service=None, account=None):
    """List all available labels."""
    if service is None:
        service = get_service(account)
    results = service.users().labels().list(userId="me").execute()
    return results.get("labels", [])


def unread_count(service=None, account=None, label="INBOX"):
    """Get unread message count."""
    if service is None:
        service = get_service(account)
    label_info = service.users().labels().get(userId="me", id=label).execute()
    return {
        "total": label_info.get("messagesTotal", 0),
        "unread": label_info.get("messagesUnread", 0),
        "threads_total": label_info.get("threadsTotal", 0),
        "threads_unread": label_info.get("threadsUnread", 0),
    }


def get_thread(service=None, account=None, thread_id=None):
    """Get all messages in a thread."""
    if service is None:
        service = get_service(account)
    thread = service.users().threads().get(userId="me", id=thread_id, format="metadata",
                                           metadataHeaders=["From", "To", "Subject", "Date"]).execute()
    messages = []
    for msg in thread.get("messages", []):
        headers = _parse_headers(msg.get("payload", {}).get("headers", []))
        messages.append({
            "id": msg["id"],
            "snippet": msg.get("snippet", ""),
            "labels": msg.get("labelIds", []),
            "from": headers.get("from", ""),
            "subject": headers.get("subject", "(no subject)"),
            "date": headers.get("date", ""),
            "unread": "UNREAD" in msg.get("labelIds", []),
        })
    return messages


def list_threads(service=None, account=None, unread_only=False, max_results=15):
    """List threads in inbox."""
    if service is None:
        service = get_service(account)

    kwargs = {"userId": "me", "labelIds": ["INBOX"], "maxResults": max_results}
    if unread_only:
        kwargs["q"] = "is:unread"

    results = service.users().threads().list(**kwargs).execute()
    threads = results.get("threads", [])

    detailed = []
    for t in threads:
        thread = service.users().threads().get(
            userId="me", id=t["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        msgs = thread.get("messages", [])
        if not msgs:
            continue
        last_msg = msgs[-1]
        first_msg = msgs[0]
        first_headers = _parse_headers(first_msg.get("payload", {}).get("headers", []))
        last_headers = _parse_headers(last_msg.get("payload", {}).get("headers", []))
        has_unread = any("UNREAD" in m.get("labelIds", []) for m in msgs)
        detailed.append({
            "threadId": t["id"],
            "subject": first_headers.get("subject", "(no subject)"),
            "last_from": last_headers.get("from", ""),
            "last_date": last_headers.get("date", ""),
            "snippet": last_msg.get("snippet", ""),
            "message_count": len(msgs),
            "has_unread": has_unread,
        })

    return detailed


def list_accounts():
    """List all authenticated accounts."""
    if not os.path.isdir(TOKENS_DIR):
        return []
    config = _load_config()
    default = config.get("default_account", "default")
    accounts = []
    for f in sorted(os.listdir(TOKENS_DIR)):
        if f.endswith(".json"):
            name = f[:-5]
            accounts.append({"name": name, "default": name == default})
    return accounts


def add_label(service=None, account=None, msg_id=None, label_name=None):
    """Add a label to a message by label name (creates if needed)."""
    if service is None:
        service = get_service(account)

    # Find or create label
    labels = list_labels(service)
    label_id = None
    for lbl in labels:
        if lbl["name"].lower() == label_name.lower():
            label_id = lbl["id"]
            break

    if not label_id:
        # Create the label
        created = service.users().labels().create(
            userId="me", body={"name": label_name}
        ).execute()
        label_id = created["id"]

    return modify_message(service=service, msg_id=msg_id, add_labels=[label_id])


def remove_label(service=None, account=None, msg_id=None, label_name=None):
    """Remove a label from a message by label name."""
    if service is None:
        service = get_service(account)

    labels = list_labels(service)
    label_id = None
    for lbl in labels:
        if lbl["name"].lower() == label_name.lower():
            label_id = lbl["id"]
            break

    if not label_id:
        print(f"Label '{label_name}' not found.", file=sys.stderr)
        return None

    return modify_message(service=service, msg_id=msg_id, remove_labels=[label_id])


# ── CLI ──────────────────────────────────────────────────────────────────────


def _format_msg_line(msg):
    """Format a message as a single line for CLI output."""
    unread = "*" if msg.get("unread") else " "
    star = "+" if msg.get("starred") else " "
    date_str = msg.get("date", "")[:22]
    sender = msg.get("from", msg.get("last_from", ""))[:30]
    subject = msg.get("subject", "(no subject)")[:60]
    mid = msg.get("id", msg.get("threadId", ""))[:16]
    return f"{unread}{star} {date_str:<22}  {sender:<30}  {subject:<60}  [{mid}]"


def _run_imap_command(imap, cmd, parsed):
    """Dispatch CLI command to IMAP backend."""
    acct = _resolve_account(parsed.account)

    if cmd == "list":
        msgs = imap.list_messages(
            account=acct, unread_only=parsed.unread,
            max_results=parsed.max, days=parsed.days, label=parsed.label,
        )
        if parsed.json:
            print(json.dumps(msgs, indent=2))
        elif not msgs:
            print("No messages found.")
        else:
            print(f"{'':1}{'':1} {'Date':<22}  {'From':<30}  {'Subject':<60}  ID")
            print("-" * 140)
            for m in msgs:
                print(_format_msg_line(m))

    elif cmd == "read":
        if not parsed.args:
            print("Usage: gmail_ops.py read <message_id>", file=sys.stderr)
            sys.exit(1)
        msg = imap.read_message(account=acct, msg_id=parsed.args[0], raw=parsed.raw)
        if not msg:
            return
        if parsed.raw or parsed.json:
            print(json.dumps(msg, indent=2, default=str))
        else:
            print(f"From:    {msg['from']}")
            print(f"To:      {msg['to']}")
            if msg.get("cc"):
                print(f"CC:      {msg['cc']}")
            print(f"Date:    {msg['date']}")
            print(f"Subject: {msg['subject']}")
            if msg["attachments"]:
                print(f"Attach:  {', '.join(msg['attachments'])}")
            print(f"{'─' * 72}")
            print(msg["body"])

    elif cmd == "search":
        if not parsed.args:
            print("Usage: gmail_ops.py search <query>", file=sys.stderr)
            sys.exit(1)
        query = " ".join(parsed.args)
        msgs = imap.search_messages(account=acct, query=query, max_results=parsed.max)
        if parsed.json:
            print(json.dumps(msgs, indent=2))
        elif not msgs:
            print("No messages found.")
        else:
            for m in msgs:
                print(_format_msg_line(m))

    elif cmd == "mark-read":
        if not parsed.args:
            sys.exit(1)
        imap.mark_read(account=acct, msg_ids=parsed.args)
        print(f"Marked {len(parsed.args)} message(s) as read.")

    elif cmd == "mark-unread":
        if not parsed.args:
            sys.exit(1)
        imap.mark_unread(account=acct, msg_ids=parsed.args)
        print(f"Marked {len(parsed.args)} message(s) as unread.")

    elif cmd == "archive":
        if not parsed.args:
            sys.exit(1)
        imap.archive_message(account=acct, msg_ids=parsed.args)
        print(f"Archived {len(parsed.args)} message(s).")

    elif cmd == "trash":
        if not parsed.args:
            sys.exit(1)
        imap.trash_message(account=acct, msg_ids=parsed.args)
        print(f"Trashed {len(parsed.args)} message(s).")

    elif cmd == "star":
        if not parsed.args:
            sys.exit(1)
        imap.star_message(account=acct, msg_ids=parsed.args)
        print(f"Starred {len(parsed.args)} message(s).")

    elif cmd == "unstar":
        if not parsed.args:
            sys.exit(1)
        imap.unstar_message(account=acct, msg_ids=parsed.args)
        print(f"Unstarred {len(parsed.args)} message(s).")

    elif cmd == "label":
        if len(parsed.args) < 2:
            sys.exit(1)
        msg_id, label_name = parsed.args[0], parsed.args[1]
        if parsed.remove:
            imap.remove_label(account=acct, msg_id=msg_id, label_name=label_name)
            print(f"Removed label '{label_name}' from {msg_id}.")
        else:
            imap.add_label(account=acct, msg_id=msg_id, label_name=label_name)
            print(f"Added label '{label_name}' to {msg_id}.")

    elif cmd == "labels":
        labels = imap.list_labels(account=acct)
        for lbl in sorted(labels, key=lambda x: x["name"]):
            ltype = lbl.get("type", "user")
            print(f"  {lbl['name']:<40}  [{lbl['id']}]  ({ltype})")

    elif cmd == "unread-count":
        counts = imap.unread_count(account=acct, label=parsed.label)
        print(f"  Total messages: {counts['total']}")
        print(f"  Unread:         {counts['unread']}")

    elif cmd == "threads":
        # IMAP doesn't support threads natively — fall back to list
        print("(Thread view not available for IMAP accounts — showing messages instead)")
        msgs = imap.list_messages(account=acct, unread_only=parsed.unread, max_results=parsed.max)
        for m in msgs:
            print(_format_msg_line(m))


def main():
    parser = argparse.ArgumentParser(description="Gmail operations")
    parser.add_argument("command", choices=[
        "list", "read", "search", "mark-read", "mark-unread",
        "archive", "trash", "star", "unstar", "label", "labels",
        "accounts", "unread-count", "threads",
    ])
    parser.add_argument("args", nargs="*", help="Command arguments")
    parser.add_argument("--account", "-a", default=None, help="Account name")
    parser.add_argument("--unread", action="store_true", help="Unread only")
    parser.add_argument("--max", type=int, default=20, help="Max results")
    parser.add_argument("--days", type=int, default=None, help="Days lookback")
    parser.add_argument("--label", default="INBOX", help="Label filter")
    parser.add_argument("--raw", action="store_true", help="Raw message output")
    parser.add_argument("--remove", action="store_true", help="Remove label instead of add")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parsed = parser.parse_args()

    cmd = parsed.command

    if cmd == "accounts":
        accts = list_accounts()
        if not accts:
            print("No accounts authenticated. Run auth_flow.py first.")
        for a in accts:
            marker = " (default)" if a["default"] else ""
            auth = " [imap]" if _is_imap_account(a["name"]) else ""
            print(f"  {a['name']}{marker}{auth}")
        return

    # ── IMAP dispatch for app_password accounts ──────────────────────────
    if _is_imap_account(parsed.account):
        imap = _get_imap_module()
        _run_imap_command(imap, cmd, parsed)
        return

    if cmd == "list":
        msgs = list_messages(
            account=parsed.account, unread_only=parsed.unread,
            max_results=parsed.max, days=parsed.days, label=parsed.label,
        )
        if parsed.json:
            print(json.dumps(msgs, indent=2))
        elif not msgs:
            print("No messages found.")
        else:
            print(f"{'':1}{'':1} {'Date':<22}  {'From':<30}  {'Subject':<60}  ID")
            print("-" * 140)
            for m in msgs:
                print(_format_msg_line(m))

    elif cmd == "read":
        if not parsed.args:
            print("Usage: gmail_ops.py read <message_id>", file=sys.stderr)
            sys.exit(1)
        msg = read_message(account=parsed.account, msg_id=parsed.args[0], raw=parsed.raw)
        if parsed.raw or parsed.json:
            print(json.dumps(msg, indent=2, default=str))
        else:
            print(f"From:    {msg['from']}")
            print(f"To:      {msg['to']}")
            if msg.get("cc"):
                print(f"CC:      {msg['cc']}")
            print(f"Date:    {msg['date']}")
            print(f"Subject: {msg['subject']}")
            print(f"Labels:  {', '.join(msg['labels'])}")
            if msg["attachments"]:
                print(f"Attach:  {', '.join(msg['attachments'])}")
            print(f"{'─' * 72}")
            print(msg["body"])

    elif cmd == "search":
        if not parsed.args:
            print("Usage: gmail_ops.py search <query>", file=sys.stderr)
            sys.exit(1)
        query = " ".join(parsed.args)
        msgs = search_messages(account=parsed.account, query=query, max_results=parsed.max)
        if parsed.json:
            print(json.dumps(msgs, indent=2))
        elif not msgs:
            print("No messages found.")
        else:
            for m in msgs:
                print(_format_msg_line(m))

    elif cmd == "mark-read":
        if not parsed.args:
            print("Usage: gmail_ops.py mark-read <msg_id> [<msg_id2> ...]", file=sys.stderr)
            sys.exit(1)
        mark_read(account=parsed.account, msg_ids=parsed.args)
        print(f"Marked {len(parsed.args)} message(s) as read.")

    elif cmd == "mark-unread":
        if not parsed.args:
            print("Usage: gmail_ops.py mark-unread <msg_id> [<msg_id2> ...]", file=sys.stderr)
            sys.exit(1)
        mark_unread(account=parsed.account, msg_ids=parsed.args)
        print(f"Marked {len(parsed.args)} message(s) as unread.")

    elif cmd == "archive":
        if not parsed.args:
            print("Usage: gmail_ops.py archive <msg_id> [<msg_id2> ...]", file=sys.stderr)
            sys.exit(1)
        archive_message(account=parsed.account, msg_ids=parsed.args)
        print(f"Archived {len(parsed.args)} message(s).")

    elif cmd == "trash":
        if not parsed.args:
            print("Usage: gmail_ops.py trash <msg_id> [<msg_id2> ...]", file=sys.stderr)
            sys.exit(1)
        trash_message(account=parsed.account, msg_ids=parsed.args)
        print(f"Trashed {len(parsed.args)} message(s).")

    elif cmd == "star":
        if not parsed.args:
            print("Usage: gmail_ops.py star <msg_id> [<msg_id2> ...]", file=sys.stderr)
            sys.exit(1)
        star_message(account=parsed.account, msg_ids=parsed.args)
        print(f"Starred {len(parsed.args)} message(s).")

    elif cmd == "unstar":
        if not parsed.args:
            print("Usage: gmail_ops.py unstar <msg_id> [<msg_id2> ...]", file=sys.stderr)
            sys.exit(1)
        unstar_message(account=parsed.account, msg_ids=parsed.args)
        print(f"Unstarred {len(parsed.args)} message(s).")

    elif cmd == "label":
        if len(parsed.args) < 2:
            print("Usage: gmail_ops.py label <msg_id> <label_name> [--remove]", file=sys.stderr)
            sys.exit(1)
        msg_id, label_name = parsed.args[0], parsed.args[1]
        if parsed.remove:
            remove_label(account=parsed.account, msg_id=msg_id, label_name=label_name)
            print(f"Removed label '{label_name}' from {msg_id}.")
        else:
            add_label(account=parsed.account, msg_id=msg_id, label_name=label_name)
            print(f"Added label '{label_name}' to {msg_id}.")

    elif cmd == "labels":
        labels = list_labels(account=parsed.account)
        for lbl in sorted(labels, key=lambda x: x["name"]):
            ltype = lbl.get("type", "user")
            print(f"  {lbl['name']:<40}  [{lbl['id']}]  ({ltype})")

    elif cmd == "unread-count":
        counts = unread_count(account=parsed.account, label=parsed.label)
        print(f"  Total messages: {counts['total']}")
        print(f"  Unread:         {counts['unread']}")
        print(f"  Total threads:  {counts['threads_total']}")
        print(f"  Unread threads: {counts['threads_unread']}")

    elif cmd == "threads":
        threads = list_threads(
            account=parsed.account, unread_only=parsed.unread, max_results=parsed.max,
        )
        if parsed.json:
            print(json.dumps(threads, indent=2))
        elif not threads:
            print("No threads found.")
        else:
            for t in threads:
                unread = "*" if t["has_unread"] else " "
                count = f"({t['message_count']})"
                print(f"{unread} {t['last_date'][:22]:<22}  {t['last_from'][:30]:<30}  "
                      f"{t['subject'][:55]:<55}  {count:>5}  [{t['threadId'][:16]}]")


if __name__ == "__main__":
    main()
