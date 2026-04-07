---
name: planner-commands
description: Quick calendar operations for the day planner -- new day startup, push schedule, resume next block, log completed blocks, check status, swap blocks, add new blocks, preview tomorrow, end-of-day recap. This skill should be used when the user says "new", "push", "resume", "log", "status", "swap", "add", "tomorrow", "recap", or any shorthand for starting a new day, shifting the calendar, starting the next focus block, marking work as done, rearranging blocks, or reviewing the day.
---

# Planner Commands

Fast calendar operations for the day planner. These replace manual Python scripting.

## Commands

All commands use the same script:

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py <command> [args]
```

### /new -- Start new day

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py new
```

Full startup briefing: current time, yesterday's wins + carryover, today's schedule, gap scan, and quality standards checklist.

### /status -- Where am I?

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py status
```

Show today's schedule with current block highlighted, time remaining, and next block.

### /push N -- Shift everything down

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py push 15
```

Push all future non-fixed, non-completed blocks by N minutes. Fixed events never move.

### /resume [N] -- Start next block now

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py resume
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py resume 5
```

Shift the next unfinished block to start now (or in N minutes).

### /log [note] -- Mark block as done

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py log
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py log "finished the report"
```

Mark the current or most recent active block as completed. Optional note gets appended.

### /swap <block1> <block2> -- Swap two blocks

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py swap "report" "email"
```

Swap the time slots of two blocks matched by keyword.

### /add "<title>" <duration_min> -- Insert new block

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py add "Quick Wins Sprint" 30
```

Insert a new block at the next available gap.

### /tomorrow -- Preview tomorrow

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py tomorrow
```

### /recap -- End-of-day wins

```bash
python3 ~/.claude/skills/planner-commands/scripts/planner_ops.py recap
```

## Rules

- Fixed events NEVER move
- Completed blocks (with checkmark prefix) NEVER move
- When shifting would push a block past a fixed event, the block is DROPPED
- All times use the configured timezone
- After any operation, briefly report the result
