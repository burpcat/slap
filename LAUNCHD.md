# Scheduling the runner with launchd

`slap.py runner` sends the queue unattended: initial emails, then follow-ups, after checking
IMAP for replies and bounces. macOS launchd starts it.

## Why launchd and not cron

Cron skips a job if the Mac was asleep at the scheduled time. A launchd LaunchAgent with
`StartCalendarInterval` runs the job as soon as the Mac wakes. A laptop that sleeps overnight
still sends in the morning.

## Install

Run these from the repo root, with the venv's Python so the plist points at it.

```
.venv/bin/python slap.py plist > ~/Library/LaunchAgents/com.slap.runner.plist
launchctl load ~/Library/LaunchAgents/com.slap.runner.plist
```

`slap.py plist` writes the interpreter path, the repo path, and one `StartCalendarInterval`
entry per day in `schedule.active_days`, each at the hour and minute of
`schedule.fire_window_start`. Logs go to `runner.log` and `runner.err.log` in the repo.
`com.slap.runner.plist.example` shows the shape for reference. Do not copy it by hand.

After you change `schedule.active_days` or `schedule.fire_window_start` in `config.yaml`,
regenerate and reload:

```
.venv/bin/python slap.py plist > ~/Library/LaunchAgents/com.slap.runner.plist
launchctl unload ~/Library/LaunchAgents/com.slap.runner.plist
launchctl load ~/Library/LaunchAgents/com.slap.runner.plist
```

## What happens at fire time

1. launchd starts `slap.py runner` at `fire_window_start` on an active day, or on wake if the
   Mac was asleep then.
2. The runner checks `active_days` itself and exits without sending if today is not listed.
3. It picks a random moment between `fire_window_start` and `fire_window_end` (default
   `09:00` to `09:15`, local time) and sleeps until then. If that moment has passed, it
   continues at once.
4. It runs the preflight checks (retrying up to `drain_retries` times), then polls IMAP for
   replies and bounces, then sends what is due: queued initial emails, due follow-ups, OOO
   resends and reminders. It waits `send_delay_min` to `send_delay_max` seconds between emails
   and stops at `daily_cap`. The rest stays queued.
5. If the reply poll fails, that run sends no follow-ups. Initial emails and reminders still go.

`active_days` is checked in two places. The plist only has entries for listed days. The runner
re-checks at run time. The second check covers a plist that lists a day you removed. It does
not cover a day you added: the plist has no entry for it until you regenerate and reload. A
manual `send --now` ignores `active_days`.

## Optional hourly sync

`slap.py sync` polls IMAP for replies and bounces and records them. It sends nothing. The
runner already polls before each send, so this job only keeps the dashboard current between
runs. It runs every hour on any day.

```
.venv/bin/python slap.py plist --job sync > ~/Library/LaunchAgents/com.slap.sync.plist
launchctl load ~/Library/LaunchAgents/com.slap.sync.plist
```

Logs go to `sync.log` and `sync.err.log`.

## One-time wake test

launchd's catch-up on wake only shows on real hardware. Test it once after installing.

1. In `config.yaml`, set `fire_window_start` and `fire_window_end` to a one-minute window about
   two minutes from now. Make sure today is in `active_days`.
2. Regenerate and reload the plist (above).
3. Put the Mac to sleep before that minute.
4. Wake it after the minute has passed.
5. Within seconds, `runner.log` should show a new run at wake time.
6. The event log should show a `run_started` and a `run_completed` event with the wake time. Use
   the dashboard's Logs page or query `slap.db`. A `run_started` followed by `run_failed` means
   launchd fired correctly and the preflight failed. The `run_failed` event's `meta.error`
   names the check, or run `slap.py doctor`. The queue is untouched.
7. Restore your real window and `active_days`, then regenerate and reload.

If nothing ran, check: the plist is stale after a config change, today is not in
`active_days`, or the interpreter path in the plist is not this repo's `.venv`.

## Troubleshooting

**The runner stopped firing.** The dashboard shows a warning when an active day's fire window
has closed with no `run_started`, `run_completed` or `run_failed` event since. Check the job:

```
launchctl print gui/$(id -u)/com.slap.runner | grep -E "last exit|runs ="
```

`last exit code = 78: EX_CONFIG` with empty `runner.log` and `runner.err.log` means macOS
refused to start the interpreter. Confirm it in the system log:

```
/usr/bin/log show --predicate 'process == "launchd"' --last 24h | grep -i slap
```

A line like `posix_spawn(.../.venv/bin/python), error 0x1 - Operation not permitted` is the cause
below.

**Cause: the repo is inside `~/Documents`, `~/Desktop` or `~/Downloads`.** macOS requires a
per-app grant to run programs from those folders. Your terminal has one, so running the runner
by hand works. A launchd job relies on a grant tied to the interpreter's code-signing
identity. Homebrew's Python is only ad-hoc signed, so that identity changes on each
`brew upgrade` or reinstall, and the headless job cannot ask for consent again. Reinstalling
Python does not fix it.

**Fix: move the repo out of the protected folders**, for example to `~/dev/slap`.

```
launchctl bootout gui/$(id -u)/com.slap.runner
mkdir -p ~/dev && mv <old path>/slap ~/dev/slap
cd ~/dev/slap
git worktree list                              # if you have linked worktrees,
git worktree repair <path-to-each-worktree>    # repair each one
python3 -m venv --clear .venv                  # the venv bakes in absolute paths
.venv/bin/pip install -r requirements.txt
.venv/bin/python slap.py plist > ~/Library/LaunchAgents/com.slap.runner.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.slap.runner.plist
```

Then check with a real launchd start. This drains anything due, so run it only when you are
ready for that.

```
.venv/bin/python slap.py doctor
launchctl kickstart -k gui/$(id -u)/com.slap.runner
/usr/bin/log show --predicate 'process == "launchd"' --last 2m | grep -i slap
```

You want `Successfully spawned python` and then `exited due to exit(0)`. Generate the plist
from the real path, not a symlink back to the old one.

## Logs

| File | Written by |
|---|---|
| `runner.log`, `runner.err.log` | the runner job: one line per email as it resolves, then a summary |
| `sync.log`, `sync.err.log` | the sync job |
| `events` table in `slap.db` | `run_started`, `run_completed`, `run_failed`, `sent`, `send_failed` (the dashboard's Logs page shows them) |
