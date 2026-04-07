#!/usr/bin/env python3
"""
Gmail IMAP backend — used for accounts with app password auth.
Same interface as gmail_ops.py API functions, but uses IMAP protocol.

Token file format for app_password accounts:
{
    "auth_method": "app_password",
    "email": "user@gmail.com",
    "app_password": "abcd efgh ijkl mnop"
}
"""

import email
import email.header
import email.utils
import imaplib
import json
import os
import re
import sys
from datetime import datetime, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
TOKENS_DIR = os.path.join(SKILL_DIR, "assets", "tokens")

IMAP_SERVER = "imap.gmail.com"
IMAP_PORT = 993


def _load_token(account):
    token_file = os.path.join(TOKENS_DIR, f"{account}.json")
    if not os.path.exists(token_file):
        print(f"ERROR: No token for account '{account}' at {token_file}", file=sys.stderr)
        sys.exit(1)
    with open(token_file) as f:
        return json.load(f)


def _connect(account):
    """Connect and authenticate via IMAP with app password."""
    token = _load_token(account)
    conn = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
    conn.login(token["email"], token["app_password"])
    return conn


def _decode_header(raw):
    """Decode MIME-encoded header value."""
    if not raw:
        return ""
    parts = email.header.decode_header(raw)
    decoded = []
    for data, charset in parts:
        if isinstance(data, bytes):
            decoded.append(data.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(data)
    return " ".join(decoded)


def _extract_text_body(msg):
    """Extract plain text body from email message."""
    if not msg.is_multipart():
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode("utf-8", errors="replace")
        return ""

    # Try text/plain first
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get("Content-Disposition"):
            payload = part.get_payload(decode=True)
            if payload:
                return payload.decode("utf-8", errors="replace")

    # Fallback to text/html stripped
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True)
            if payload:
                html = payload.decode("utf-8", errors="replace")
                text = re.sub(r"<[^>]+>", " ", html)
                return re.sub(r"\s+", " ", text).strip()

    return ""


def _get_attachment_names(msg):
    """Get list of attachment filenames."""
    names = []
    if msg.is_multipart():
        for part in msg.walk():
            filename = part.get_filename()
            if filename:
                names.append(_decode_header(filename))
    return names


def _quote_folder(name):
    """Quote IMAP folder names with special characters."""
    if name == "INBOX":
        return name
    return f'"{name}"'


def _imap_folder(label):
    """Map label names to quoted IMAP folder names."""
    mapping = {
        "INBOX": "INBOX",
        "STARRED": "[Gmail]/Starred",
        "SENT": "[Gmail]/Sent Mail",
        "DRAFTS": "[Gmail]/Drafts",
        "TRASH": "[Gmail]/Trash",
        "SPAM": "[Gmail]/Spam",
        "IMPORTANT": "[Gmail]/Important",
    }
    return _quote_folder(mapping.get(label, label))


# ── Core Operations ──────────────────────────────────────────────────────────


def list_messages(account=None, query="", label="INBOX", unread_only=False,
                  max_results=20, days=None):
    """List messages via IMAP."""
    conn = _connect(account)
    conn.select(_imap_folder(label), readonly=True)

    # Build IMAP search criteria
    criteria_parts = []
    if unread_only:
        criteria_parts.append("UNSEEN")
    if days:
        since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
        criteria_parts.append(f"SINCE {since}")
    if query:
        # Use Gmail's X-GM-RAW for full query syntax support
        criteria_parts.append(f'X-GM-RAW "{query}"')

    search_str = " ".join(criteria_parts) if criteria_parts else "ALL"

    status, data = conn.uid("search", None, search_str)
    if status != "OK":
        conn.logout()
        return []

    uids = data[0].split()
    if not uids:
        conn.logout()
        return []

    # Take most recent N
    uids = uids[-max_results:]
    uids.reverse()

    messages = []
    for uid in uids:
        status, msg_data = conn.uid(
            "fetch", uid,
            "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE)] X-GM-MSGID)"
        )
        if status != "OK" or not msg_data or not msg_data[0]:
            continue

        # Parse response
        raw_response = msg_data[0]
        if isinstance(raw_response, tuple):
            meta_line = raw_response[0].decode("utf-8", errors="replace") if isinstance(raw_response[0], bytes) else str(raw_response[0])
            header_bytes = raw_response[1] if len(raw_response) > 1 else b""
        else:
            continue

        # Parse flags
        flags = ""
        flags_match = re.search(r"FLAGS \(([^)]*)\)", meta_line)
        if flags_match:
            flags = flags_match.group(1)

        # Parse X-GM-MSGID for stable ID
        gmid_match = re.search(r"X-GM-MSGID (\d+)", meta_line)
        msg_id = gmid_match.group(1) if gmid_match else uid.decode()

        # Parse headers
        header_msg = email.message_from_bytes(
            header_bytes if isinstance(header_bytes, bytes) else header_bytes.encode()
        )

        # Get snippet via partial body fetch
        snippet = ""
        status2, body_data = conn.uid("fetch", uid, "(BODY.PEEK[TEXT]<0.300>)")
        if status2 == "OK" and body_data and body_data[0] and isinstance(body_data[0], tuple):
            snippet_raw = body_data[0][1]
            if isinstance(snippet_raw, bytes):
                snippet = snippet_raw.decode("utf-8", errors="replace")[:200]
            snippet = re.sub(r"\s+", " ", snippet).strip()

        messages.append({
            "id": msg_id,
            "threadId": "",
            "from": _decode_header(header_msg.get("From", "")),
            "to": _decode_header(header_msg.get("To", "")),
            "subject": _decode_header(header_msg.get("Subject", "(no subject)")),
            "date": header_msg.get("Date", ""),
            "snippet": snippet,
            "labels": [],
            "unread": "\\Seen" not in flags,
            "starred": "\\Flagged" in flags,
        })

    conn.logout()
    return messages


def read_message(account=None, msg_id=None, raw=False):
    """Read a full message by Gmail message ID."""
    conn = _connect(account)
    conn.select("INBOX", readonly=True)

    # Search by X-GM-MSGID
    status, data = conn.uid("search", None, f"X-GM-MSGID {msg_id}")
    if status != "OK" or not data[0]:
        # Try All Mail if not in INBOX
        conn.select('"[Gmail]/All Mail"', readonly=True)
        status, data = conn.uid("search", None, f"X-GM-MSGID {msg_id}")

    if status != "OK" or not data[0]:
        conn.logout()
        print(f"Message {msg_id} not found.", file=sys.stderr)
        return None

    uid = data[0].split()[0]
    status, msg_data = conn.uid("fetch", uid, "(FLAGS RFC822)")
    conn.logout()

    if status != "OK" or not msg_data[0]:
        return None

    raw_email = msg_data[0][1]
    msg = email.message_from_bytes(raw_email)

    if raw:
        return {"raw": raw_email.decode("utf-8", errors="replace")}

    meta_line = msg_data[0][0].decode("utf-8", errors="replace") if isinstance(msg_data[0][0], bytes) else str(msg_data[0][0])
    flags = ""
    flags_match = re.search(r"FLAGS \(([^)]*)\)", meta_line)
    if flags_match:
        flags = flags_match.group(1)

    body = _extract_text_body(msg)
    attachments = _get_attachment_names(msg)

    return {
        "id": msg_id,
        "threadId": "",
        "labels": [],
        "from": _decode_header(msg.get("From", "")),
        "to": _decode_header(msg.get("To", "")),
        "cc": _decode_header(msg.get("Cc", "")),
        "subject": _decode_header(msg.get("Subject", "(no subject)")),
        "date": msg.get("Date", ""),
        "body": body,
        "snippet": body[:200] if body else "",
        "unread": "\\Seen" not in flags,
        "starred": "\\Flagged" in flags,
        "has_attachments": bool(attachments),
        "attachments": attachments,
    }


def search_messages(account=None, query="", max_results=20):
    """Search using Gmail query syntax via X-GM-RAW."""
    conn = _connect(account)
    conn.select('"[Gmail]/All Mail"', readonly=True)

    status, data = conn.uid("search", None, f'X-GM-RAW "{query}"')
    if status != "OK" or not data[0]:
        conn.logout()
        return []

    uids = data[0].split()[-max_results:]
    uids.reverse()

    messages = []
    for uid in uids:
        status, msg_data = conn.uid(
            "fetch", uid,
            "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE)] X-GM-MSGID)"
        )
        if status != "OK" or not msg_data or not msg_data[0] or not isinstance(msg_data[0], tuple):
            continue

        meta_line = msg_data[0][0].decode("utf-8", errors="replace") if isinstance(msg_data[0][0], bytes) else str(msg_data[0][0])
        header_bytes = msg_data[0][1]

        flags_match = re.search(r"FLAGS \(([^)]*)\)", meta_line)
        flags = flags_match.group(1) if flags_match else ""

        gmid_match = re.search(r"X-GM-MSGID (\d+)", meta_line)
        mid = gmid_match.group(1) if gmid_match else uid.decode()

        header_msg = email.message_from_bytes(
            header_bytes if isinstance(header_bytes, bytes) else header_bytes.encode()
        )

        messages.append({
            "id": mid,
            "threadId": "",
            "from": _decode_header(header_msg.get("From", "")),
            "to": _decode_header(header_msg.get("To", "")),
            "subject": _decode_header(header_msg.get("Subject", "(no subject)")),
            "date": header_msg.get("Date", ""),
            "snippet": "",
            "labels": [],
            "unread": "\\Seen" not in flags,
            "starred": "\\Flagged" in flags,
        })

    conn.logout()
    return messages


def _modify_flags(account, msg_ids, add_flags=None, remove_flags=None, folder="INBOX"):
    """Modify IMAP flags on messages by Gmail message ID."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    conn = _connect(account)
    conn.select(folder)

    for mid in msg_ids:
        status, data = conn.uid("search", None, f"X-GM-MSGID {mid}")
        if status != "OK" or not data[0]:
            # Try All Mail
            conn.select('"[Gmail]/All Mail"')
            status, data = conn.uid("search", None, f"X-GM-MSGID {mid}")
            if status != "OK" or not data[0]:
                continue

        uid = data[0].split()[0]
        if add_flags:
            conn.uid("store", uid, "+FLAGS", f"({add_flags})")
        if remove_flags:
            conn.uid("store", uid, "-FLAGS", f"({remove_flags})")

    conn.logout()


def mark_read(account=None, msg_ids=None):
    _modify_flags(account, msg_ids, add_flags="\\Seen")


def mark_unread(account=None, msg_ids=None):
    _modify_flags(account, msg_ids, remove_flags="\\Seen")


def star_message(account=None, msg_ids=None):
    _modify_flags(account, msg_ids, add_flags="\\Flagged")


def unstar_message(account=None, msg_ids=None):
    _modify_flags(account, msg_ids, remove_flags="\\Flagged")


def archive_message(account=None, msg_ids=None):
    """Archive by removing from INBOX (move to All Mail)."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    conn = _connect(account)
    conn.select("INBOX")

    for mid in msg_ids:
        status, data = conn.uid("search", None, f"X-GM-MSGID {mid}")
        if status != "OK" or not data[0]:
            continue
        uid = data[0].split()[0]
        # In Gmail IMAP, deleting from INBOX archives (moves to All Mail)
        conn.uid("store", uid, "+FLAGS", "(\\Deleted)")

    conn.expunge()
    conn.logout()


def trash_message(account=None, msg_ids=None):
    """Move messages to trash."""
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    conn = _connect(account)
    conn.select("INBOX")

    for mid in msg_ids:
        status, data = conn.uid("search", None, f"X-GM-MSGID {mid}")
        if status != "OK" or not data[0]:
            conn.select('"[Gmail]/All Mail"')
            status, data = conn.uid("search", None, f"X-GM-MSGID {mid}")
            if status != "OK" or not data[0]:
                continue

        uid = data[0].split()[0]
        conn.uid("copy", uid, '"[Gmail]/Trash"')
        conn.uid("store", uid, "+FLAGS", "(\\Deleted)")

    conn.expunge()
    conn.logout()


def list_labels(account=None):
    """List available labels/folders."""
    conn = _connect(account)
    status, data = conn.list()
    conn.logout()

    labels = []
    if status != "OK":
        return labels

    for item in data:
        if isinstance(item, bytes):
            decoded = item.decode("utf-8", errors="replace")
        else:
            decoded = str(item)
        # Parse IMAP LIST response: (\Flags) "delimiter" "name"
        match = re.match(r'\(([^)]*)\)\s+"([^"]+)"\s+"?([^"]+)"?', decoded)
        if match:
            flags, delimiter, name = match.groups()
            labels.append({
                "id": name,
                "name": name.replace("[Gmail]/", ""),
                "type": "system" if "[Gmail]" in name else "user",
            })

    return labels


def unread_count(account=None, label="INBOX"):
    """Get unread message count."""
    conn = _connect(account)
    folder = _imap_folder(label)
    status, data = conn.status(f'"{folder}"', "(MESSAGES UNSEEN)")
    conn.logout()

    if status != "OK":
        return {"total": 0, "unread": 0, "threads_total": 0, "threads_unread": 0}

    response = data[0].decode("utf-8") if isinstance(data[0], bytes) else str(data[0])
    messages_match = re.search(r"MESSAGES (\d+)", response)
    unseen_match = re.search(r"UNSEEN (\d+)", response)

    total = int(messages_match.group(1)) if messages_match else 0
    unread = int(unseen_match.group(1)) if unseen_match else 0

    return {
        "total": total,
        "unread": unread,
        "threads_total": total,  # IMAP doesn't track threads natively
        "threads_unread": unread,
    }


def add_label(account=None, msg_id=None, label_name=None):
    """Add a label by copying to that IMAP folder."""
    conn = _connect(account)
    conn.select('"[Gmail]/All Mail"')

    status, data = conn.uid("search", None, f"X-GM-MSGID {msg_id}")
    if status != "OK" or not data[0]:
        conn.logout()
        return None

    uid = data[0].split()[0]
    conn.uid("copy", uid, label_name)
    conn.logout()


def remove_label(account=None, msg_id=None, label_name=None):
    """Remove a label — limited support via IMAP."""
    # Gmail IMAP label removal is limited; X-GM-LABELS extension needed
    conn = _connect(account)
    conn.select(label_name)

    status, data = conn.uid("search", None, f"X-GM-MSGID {msg_id}")
    if status != "OK" or not data[0]:
        conn.logout()
        return None

    uid = data[0].split()[0]
    conn.uid("store", uid, "+FLAGS", "(\\Deleted)")
    conn.expunge()
    conn.logout()


def list_accounts():
    """List accounts (same as gmail_ops — shared token dir)."""
    from gmail_ops import list_accounts as _list_accounts
    return _list_accounts()
