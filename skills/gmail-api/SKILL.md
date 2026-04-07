---
name: gmail-api
description: Gmail API operations -- check email, triage inbox, search, mark read/unread, label, archive, and organize messages across multiple Google accounts. This skill should be used when the user asks to check email, triage inbox, read messages, search email, mark emails as read, organize email, label messages, archive, or interact with Gmail in any way. Trigger phrases include "check my email", "triage my inbox", "email", "gmail", "mark as read", "unread emails", "search email", "archive emails", "organize my inbox", "email triage".
---

# Gmail API

## Overview

Portable Gmail API skill for reading, triaging, searching, labeling, archiving, and organizing email across multiple Google accounts. Supports AI-powered triage via Claude Code (in-context, no extra cost) or OpenRouter (configurable model). All scripts use relative paths -- works from any directory on any machine.

## Prerequisites -- Gmail API Must Be Enabled

This skill reuses the same Google Cloud project as gcal-api. Before first use, **enable the Gmail API** in Google Cloud Console:

1. Go to https://console.cloud.google.com/apis/library/gmail.googleapis.com
2. Select your project
3. Click **Enable**

## Self-Contained Setup

**Zero manual steps after enabling the Gmail API.** Scripts auto-install Python dependencies from the bundled `requirements.txt` on first run.

**Authentication:**
OAuth credentials and tokens live in `assets/`:
- `assets/oauth_credentials.json` -- Google OAuth client config (shared with gcal-api)
- `assets/tokens/<account>.json` -- Per-account refresh tokens (auto-refresh on each use)
- `assets/config.json` -- Default account and AI provider settings

### Adding an Account

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/auth_flow.py                    # Default account
python3 ${CLAUDE_SKILL_DIR}/scripts/auth_flow.py --account work     # Named account
python3 ${CLAUDE_SKILL_DIR}/scripts/auth_flow.py --account personal # Another account
python3 ${CLAUDE_SKILL_DIR}/scripts/auth_flow.py --list             # List accounts
```

### Setting the Default Account

Edit `${CLAUDE_SKILL_DIR}/assets/config.json`:

```json
{"default_account": "work", "ai": {"provider": "claude-code"}}
```

## Operations

All commands accept `--account NAME` (or `-a NAME`) to target a specific account. All commands support `--json` for machine-readable output.

### Check Inbox / List Messages

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py list                         # Inbox, last 20
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py list --unread                # Unread only
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py list --days 3 --max 50       # Last 3 days
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py list --label STARRED          # Starred messages
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py list -a work --unread --json  # Work account, JSON
```

### Read a Message

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py read <message_id>
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py read <message_id> --raw  # Full raw JSON
```

### Search

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py search "from:client@example.com"
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py search "subject:invoice has:attachment"
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py search "is:unread newer_than:2d" --max 50
```

### Mark Read / Unread, Archive, Trash, Star (Batch)

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py mark-read <msg_id1> <msg_id2>
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py mark-unread <msg_id>
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py archive <msg_id1> <msg_id2>
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py trash <msg_id>
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py star <msg_id>
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py unstar <msg_id>
```

### Label Management

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py labels                          # List all labels
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py label <msg_id> "Clients"        # Add label
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py label <msg_id> "Clients" --remove
```

### Threads

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py threads                # Recent threads
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py threads --unread       # Unread threads only
```

### Unread Count

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py unread-count
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_ops.py unread-count -a work
```

## AI-Powered Triage

The triage script categorizes unread emails into URGENT / ACTION / REVIEW / ARCHIVE buckets.

### Running Triage

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_triage.py
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_triage.py -a work
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_triage.py --all-accounts
python3 ${CLAUDE_SKILL_DIR}/scripts/gmail_triage.py --provider openrouter --model anthropic/claude-sonnet-4
```

## Using as a Python Library

```python
import sys, os
sys.path.insert(0, os.path.join(os.environ.get("CLAUDE_SKILL_DIR", "."), "scripts"))
from gmail_ops import (get_service, list_messages, read_message, search_messages,
                       mark_read, archive_message, add_label, list_labels,
                       unread_count, list_accounts)

service = get_service(account="work")
unread = list_messages(service=service, unread_only=True, max_results=10)
```

## Resources

### scripts/
- `auth_flow.py` -- Multi-account OAuth authorization flow
- `gmail_ops.py` -- All email operations (CLI + importable library)
- `gmail_imap.py` -- IMAP backend for app-password accounts
- `gmail_triage.py` -- AI-powered inbox triage

### references/
- `gmail_queries.md` -- Gmail search query syntax reference

### assets/
- `oauth_credentials.json` -- Google OAuth client configuration
- `config.json` -- Default account and AI provider configuration
- `tokens/` -- Per-account OAuth tokens
