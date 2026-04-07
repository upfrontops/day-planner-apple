# Peer Agent Protocol

Two Claude Code agents work in split-screen on the same machine. They coordinate via file-based messaging to avoid conflicts.

## Agents

| Agent | Role | Owns |
|-------|------|------|
| **planner** | Scheduler, calendar ops, work log, accountability | Calendar API, task-backlog.md, schedule |
| **helper** | Researcher, executor, builder | Research files, drafts, workspace |

## Messaging

Messages are JSON files in inbox directories:
- **To planner:** `peer/inbox-planner/`
- **To helper:** `peer/inbox-helper/`

### Send a message
```bash
python3 peer/peer_msg.py send \
  --to helper --type request --subject "Research topic X" \
  --body "Find information about X and report back"
```

### Check your inbox
```bash
python3 peer/peer_msg.py check --who planner --unread
```

### Reply to a request
```bash
python3 peer/peer_msg.py send \
  --to planner --type response --subject "Research complete" \
  --body "Found 3 options..." --reply-to <original_msg_id>
```

## Message Types

| Type | When |
|------|------|
| `request` | One agent needs the other to do something |
| `response` | Answering a request (include `--reply-to`) |
| `info` | FYI -- no action needed, just awareness |
| `calendar-update` | Planner notifying helper of schedule changes |
| `ack` | Simple acknowledgment |

## Rules

1. **Check inbox at the START of every turn** (before doing anything else)
2. **Planner OWNS the calendar.** Helper never calls gcal API directly -- sends a `request` to planner instead.
3. **Helper OWNS research/execution.** Planner doesn't dig into research -- sends requests to helper.
4. **Don't edit the same file.** If both need to update task-backlog.md, one sends the update as a message and the other applies it.
5. **Respond to requests promptly.** If you see a pending request, handle it before starting new work.
6. **High priority = interrupt.** Drop current work and handle immediately.
7. **Always reply to requests.** Even if the answer is "can't do this right now."

## Ownership Boundaries

### Planner owns (helper must NOT touch):
- Calendar API via CalDAV (all create/update/delete)
- `task-backlog.md`
- Schedule decisions, time allocation
- Work log / retrospective entries

### Helper owns (planner should delegate):
- Research workspace
- Web research, API calls, email searches
- File creation for deliverables (proposals, scripts, etc.)

### Shared (coordinate before touching):
- `peer/` (messaging -- both read/write their inboxes)
