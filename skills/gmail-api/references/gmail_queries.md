# Gmail Search Query Syntax

Quick reference for building Gmail search queries used with the `search` command.

## Common Operators

| Operator | Example | Description |
|----------|---------|-------------|
| `from:` | `from:jane@example.com` | Messages from a sender |
| `to:` | `to:me` | Messages sent to |
| `subject:` | `subject:invoice` | Words in subject line |
| `has:attachment` | `has:attachment` | Messages with attachments |
| `filename:` | `filename:pdf` | Attachment type/name |
| `is:unread` | `is:unread` | Unread messages |
| `is:starred` | `is:starred` | Starred messages |
| `is:important` | `is:important` | Marked important |
| `label:` | `label:work` | Messages with label |
| `in:` | `in:inbox`, `in:trash` | Messages in location |
| `after:` | `after:2026/01/01` | After date |
| `before:` | `before:2026/03/01` | Before date |
| `older_than:` | `older_than:7d` | Older than period (d/m/y) |
| `newer_than:` | `newer_than:2d` | Newer than period |
| `larger:` | `larger:5M` | Larger than size |
| `smaller:` | `smaller:100K` | Smaller than size |

## Combining Operators

- **AND** (implicit): `from:jane subject:invoice` — both must match
- **OR**: `from:jane OR from:bob` — either matches
- **NOT / -**: `-from:noreply` — exclude matches
- **Group**: `{from:jane from:bob}` — matches either (same as OR)
- **Exact phrase**: `"quarterly report"` — exact phrase match

## Useful Compound Queries

```
# Unread from real people (not automated)
is:unread -category:promotions -category:social -category:updates

# Important unread in last 3 days
is:unread is:important newer_than:3d

# Attachments from specific sender
from:client@example.com has:attachment

# Large old emails (cleanup)
older_than:1y larger:10M

# Calendar invites
filename:ics OR subject:invitation

# Invoices and receipts
subject:(invoice OR receipt OR payment) has:attachment
```
