#!/usr/bin/env python3
"""
Peer messaging between planner and helper Claude Code agents.

Usage:
  # Send a message
  python3 peer_msg.py send --to helper --type request --subject "Research X" --body "Details..."
  python3 peer_msg.py send --to planner --type response --subject "Done" --body "..." --reply-to <msg_id>

  # Check inbox
  python3 peer_msg.py check --who planner          # All messages
  python3 peer_msg.py check --who planner --unread  # Only unread

  # Read a specific message
  python3 peer_msg.py read <msg_id> --who planner

  # Mark as read
  python3 peer_msg.py ack <msg_id> --who planner

  # List pending requests (unanswered)
  python3 peer_msg.py pending --who helper

Library:
  from peer_msg import send_msg, check_inbox, read_msg, ack_msg, pending_requests
"""

import argparse
import json
import os
import sys
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

PEER_DIR = os.path.dirname(os.path.abspath(__file__))
INBOX_PLANNER = os.path.join(PEER_DIR, "inbox-planner")
INBOX_HELPER = os.path.join(PEER_DIR, "inbox-helper")
TZ = ZoneInfo("America/New_York")


def _inbox(who):
    return INBOX_PLANNER if who == "planner" else INBOX_HELPER


def _now():
    return datetime.now(TZ).isoformat()


def send_msg(to, msg_type, subject, body, priority="normal", reply_to=None):
    """Send a message to a peer agent's inbox. Returns the message ID."""
    sender = "helper" if to == "planner" else "planner"
    msg_id = datetime.now(TZ).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    msg = {
        "id": msg_id,
        "from": sender,
        "to": to,
        "type": msg_type,
        "subject": subject,
        "body": body,
        "priority": priority,
        "reply_to": reply_to,
        "timestamp": _now(),
        "read": False,
    }
    inbox_dir = _inbox(to)
    os.makedirs(inbox_dir, exist_ok=True)
    path = os.path.join(inbox_dir, f"{msg_id}.json")
    with open(path, "w") as f:
        json.dump(msg, f, indent=2)
    print(f"Sent [{msg_type}] to {to}: {subject} (id: {msg_id})")
    return msg_id


def check_inbox(who, unread_only=False):
    """Check a peer's inbox. Returns list of messages sorted by time."""
    inbox = _inbox(who)
    if not os.path.isdir(inbox):
        return []
    msgs = []
    for fname in sorted(os.listdir(inbox)):
        if not fname.endswith(".json"):
            continue
        with open(os.path.join(inbox, fname)) as f:
            msg = json.load(f)
        if unread_only and msg.get("read"):
            continue
        msgs.append(msg)
    return msgs


def read_msg(msg_id, who):
    """Read a specific message by ID."""
    inbox = _inbox(who)
    path = os.path.join(inbox, f"{msg_id}.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def ack_msg(msg_id, who):
    """Mark a message as read."""
    inbox = _inbox(who)
    path = os.path.join(inbox, f"{msg_id}.json")
    if not os.path.exists(path):
        return False
    with open(path) as f:
        msg = json.load(f)
    msg["read"] = True
    with open(path, "w") as f:
        json.dump(msg, f, indent=2)
    return True


def pending_requests(who):
    """Get unanswered requests in a peer's inbox."""
    msgs = check_inbox(who)
    request_ids = {m["id"] for m in msgs if m["type"] == "request"}
    replied_ids = {m.get("reply_to") for m in msgs if m["type"] == "response" and m.get("reply_to")}
    other = "helper" if who == "planner" else "planner"
    other_msgs = check_inbox(other)
    replied_ids.update({m.get("reply_to") for m in other_msgs if m["type"] == "response"})
    pending = [m for m in msgs if m["type"] == "request" and m["id"] not in replied_ids]
    return pending


def main():
    parser = argparse.ArgumentParser(description="Peer messaging between Claude Code agents")
    sub = parser.add_subparsers(dest="cmd")

    p_send = sub.add_parser("send")
    p_send.add_argument("--to", required=True, choices=["planner", "helper"])
    p_send.add_argument("--type", required=True, choices=["request", "response", "info", "calendar-update", "ack"])
    p_send.add_argument("--subject", required=True)
    p_send.add_argument("--body", required=True)
    p_send.add_argument("--priority", default="normal", choices=["high", "normal", "low"])
    p_send.add_argument("--reply-to", default=None)

    p_check = sub.add_parser("check")
    p_check.add_argument("--who", required=True, choices=["planner", "helper"])
    p_check.add_argument("--unread", action="store_true")

    p_read = sub.add_parser("read")
    p_read.add_argument("msg_id")
    p_read.add_argument("--who", required=True, choices=["planner", "helper"])

    p_ack = sub.add_parser("ack")
    p_ack.add_argument("msg_id")
    p_ack.add_argument("--who", required=True, choices=["planner", "helper"])

    p_pending = sub.add_parser("pending")
    p_pending.add_argument("--who", required=True, choices=["planner", "helper"])

    args = parser.parse_args()

    if args.cmd == "send":
        send_msg(args.to, args.type, args.subject, args.body, args.priority, args.reply_to)

    elif args.cmd == "check":
        msgs = check_inbox(args.who, args.unread)
        if not msgs:
            print(f"No {'unread ' if args.unread else ''}messages for {args.who}")
            return
        for m in msgs:
            status = "UNREAD" if not m.get("read") else "read"
            pri = f" [{m['priority'].upper()}]" if m["priority"] != "normal" else ""
            print(f"  [{status}]{pri} {m['timestamp'][:19]} | {m['from']} -> {m['to']} | "
                  f"{m['type']}: {m['subject']} (id: {m['id']})")

    elif args.cmd == "read":
        msg = read_msg(args.msg_id, args.who)
        if msg:
            print(json.dumps(msg, indent=2))
        else:
            print(f"Message {args.msg_id} not found in {args.who}'s inbox")

    elif args.cmd == "ack":
        if ack_msg(args.msg_id, args.who):
            print(f"Marked {args.msg_id} as read")
        else:
            print(f"Message {args.msg_id} not found")

    elif args.cmd == "pending":
        reqs = pending_requests(args.who)
        if not reqs:
            print(f"No pending requests for {args.who}")
            return
        for m in reqs:
            print(f"  [{m['priority'].upper()}] {m['timestamp'][:19]} | {m['subject']}")
            print(f"    {m['body'][:200]}")
            print(f"    id: {m['id']}")
            print()

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
