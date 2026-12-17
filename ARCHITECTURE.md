# Architecture

How slap is built and why. For setup see [`README.md`](README.md), for daily use
[`USAGE.md`](USAGE.md). The code is the source of truth. If this file and the code disagree,
fix this file.

## Overview

slap sends cold job-outreach email through the owner's Gmail, runs its own follow-up
schedule, and stops following up when the contact replies. One SQLite file holds everything.

```
Claude Code ──MCP──> slap_mcp.py ──> slap/leads.py, slap/outreach.py ─┐
CLI (slap.py send) ──────────────────────────> slap/queue.py ─────────┤  queued event
                                                                       v  + staged.json
launchd ──> slap.py runner ──> slap/runner.py ──> smtp.py (send)   slap.db (events)
                                      └────────> imap.py (replies, bounces)
Browser ──> slap.py dashboard (Flask, 127.0.0.1) ──reads──> slap.db
```

**Stack.** Python, stdlib `argparse`, SQLite, Flask for the dashboard's JSON API and static
files, `PyYAML` for config, `pypdf` to validate résumé PDFs, the `mcp` SDK for the MCP
server. The dashboard frontend is React, TypeScript and Vite (`slap/frontend/`). There is no
ORM, no task queue and no background worker. The runner is a script that launchd starts.

## The event log is the truth

`events` is append-only. Rows are never updated or deleted. `recipients` is a derived cache
that holds current state per recipient. `slap.py rebuild` replays `events` to regenerate it,
and a test checks that a rebuilt cache equals the live one. Every other number (dedup,
domain index, dashboard panels, daily-cap accounting) is a query over the log.

- Timestamps are UTC. Local time is for display only.
- Event types include `queued`, `sent`, `send_failed`, `reply`, `bounce`, `ooo_tagged`,
  `requeued`, `reply_reviewed`, `stopped`, `interaction`, `linkedin_gate`, `run_started`,
  `run_completed`, `run_failed` and `lead`. `lead` and the `run_*` types have no recipient and
  never touch the cache.
- `type` has a SQL `CHECK` constraint. Adding a type means migrating the table in place on
  `connect()`. The migration runs inside one explicit transaction (see "Notable bugs").
- `click` and `draft_created` stay in the constraint, and the `gmass_*` columns stay in the
  table, so old rows from the GMass era remain valid. Nothing writes them now.

Diagnostics that are not state transitions stay out of the log. `template-reload` writes its
failure report to `template_reload_failures.json`, not to an event.

## Queue and runner

**Queue = events.** Staging writes a `queued` event and a manifest,
`workdir/<campaign>/<recipient>/staged.json`. The manifest holds the rendered subject and
bodies, the cadence, the attachment name and source path, and the raw field values (so
`template-reload` can re-render). There is no separate queue table.

**The runner is stateless.** `slap.py runner` asks "what is queued and due?" and sends it
(`runner.drain`). The due lists are in `slap/queue.py`: `due_recipients` (initial sends),
`due_for_followup`, `due_for_ooo_resend`, `due_for_remind`. A drain:

1. Runs doctor's global checks, retrying `drain_retries` times. A failure writes `run_failed`
   and leaves the queue alone.
2. Polls IMAP for replies, then bounces.
3. Selects due rows, caps them at the day's headroom (`daily_cap` minus sends today minus an
   estimate of follow-ups due today) and sends them with a random delay between.
4. Writes `sent` or `send_failed` per recipient, then `run_completed`.

**Stop on reply, at fire time.** Replies are ingested before follow-ups are selected, so a
recipient who replied since the last run has status `replied` and is not selected. If the
reply poll fails, that drain sends no follow-ups. Initial emails and reminders still go. A
bounce-poll failure only logs. This is the one hard correctness rule.

**Follow-up timing.** `cadence[i]` is the gap in days from the previous stage. The Nth
follow-up is due on `first_sent_at + sum(cadence[:N])`, counted on the local calendar
(`slap/stages.py`). Each recipient's staged cadence overrides the persona default, which is how
"send only N follow-ups" works: the cadence is cut to a prefix.

**Send once.** `smtp.send_message` is one call: STARTTLS on `smtp.gmail.com:587`, login with
the App Password, one `send_message`. There is no draft step. A failed send raises before the
message reaches Gmail, writes `send_failed`, and stays due for the next run. The returned
`Message-ID` is stored on the `sent` event. Bodies are plain text.

**Threading.** Follow-ups, OOO resends and reminders set `In-Reply-To` to the recipient's
initial `Message-ID`. `References` carries every `Message-ID` already sent to that recipient,
in order (RFC 5322).

**Replies and bounces** (`slap/imap.py`). Each poll reads headers only, from the newest 300
messages in `INBOX`. A message is a reply when its `In-Reply-To` or `References` names a
`Message-ID` slap sent. Replies dedupe on the reply's own `Message-ID`. A message is a bounce
when it is a `multipart/report` or comes from mailer-daemon or postmaster, and its
`X-Failed-Recipients` names an address slap contacted. A bounce sets status `bounced`, which
removes the recipient from every active query.

**One-recipient blast radius.** Each send sits in its own exception boundary. A bad manifest,
a missing attachment or an SMTP error affects that recipient only and never double-sends.

## The MCP layer

`slap_mcp.py` is a stdio MCP server. Claude Code runs one process per session. Its tools:
`slap_capture`, `slap_application`, `slap_save_drop`, `slap_applied`, `slap_profile`,
`slap_save_answer`, `slap_stars`. Only `slap_applied` can queue an email.

- **Leads** (`slap/leads.py`). A posting is a series of recipientless `lead` events keyed by
  `meta.lead_id`, a hash of the normalized URL. Tracking parameters and apply or confirmation
  steps fold into the posting's URL. `meta.stage` is `captured`, `details`, `drafted` or
  `applied`. A lead's state is a fold of its events. The "current application" is the lead
  with the latest event. A lead counts as staged when a `queued` event carries its `lead_id`.
- **`outreach.apply`** (`slap/outreach.py`) is the only path to the queue. It takes an
  exclusive file lock (`workdir/.stage.lock`), because every Claude Code session runs its own
  server process. Under the lock it records the applied résumé with its SHA-256, then:
  returns `already_staged` if the lead is queued, `incomplete` if a field or the contact is
  missing, rejects a `to` that is not the lead's contact, returns `busy` if the contact has an
  unsent email, returns `needs_confirm` on duplicate warnings, runs doctor, copies the résumé
  PDF to `applied-resume.pdf` and checks the copy's hash, renders the email once, and calls
  `stage_recipient`.
- **Résumé snapshot.** The runner attaches `applied-resume.pdf`, not the file in `docs/`. If you
  re-export a résumé after applying, the company's copy and the email's copy stay the same. If
  the file changed before the snapshot, staging refuses.
- **Render once.** The final subject and bodies are rendered at apply time and stored in the
  manifest. The runner sends that text and renders nothing.
- **`dropcheck`** (`slap/dropcheck.py`) checks a saved drop for unbacked numbers, banned
  phrases, bullet shape and a missing "about". It warns and never blocks.
- **Per-chat memory.** The `star.json` index and the job description go to Claude once per
  server process. The tools take `include_index` and `include_jd` to send them again.
- `star.json` comes from `references_dir`. `slap_stars` drops its generated `permutations`.

The hard rules: nothing queues for a posting the owner did not apply to, a posting queues at
most once, and follow-ups stop on a reply.

## Dashboard

`slap.py dashboard` starts Flask on `127.0.0.1:5050`. It serves the built React bundle
(`slap/static/dist/`, gitignored, built with `npm --prefix slap/frontend run build`) and a JSON
API under `/api/`. The process never runs Node. If the bundle is missing, the command prints
the build command and exits.

- Reads come from SQLite on each request: engagement, warm-but-silent, bounces, replies and
  the per-recipient timelines. There is no cache and no background thread. `POST /api/refresh`
  runs the IMAP reply and bounce poll and returns the counts.
- Each request opens its own SQLite connection.
- Every `/api/` route refuses a request whose `Host` is not localhost, or whose `Origin` is not a
  localhost page (HTTP 403). This blocks DNS rebinding and cross-site posts from other tabs.
- Writes (`tag`, `stop`, `resend`, `linkedin-replied`, `followed-up`, `remind`, hide) call the
  same functions the CLI calls. Each one appends an event.
- "Stopped" is read from the existence of a `stopped` event, not from `recipients.status`,
  because a later reply or bounce overwrites that column.
- The runner's silence is detected from the event log. If an active day's fire window closed
  with no `run_*` event since the last one, the dashboard warns.

## Campaigns, templates and config

- `campaigns/<name>/` is discovered by the presence of `campaign.yaml`. `load_campaign`
  validates the schema and the cross references (persona exists, résumé tags exist, one
  `stageN.txt` per cadence entry, every `{{key}}` is a field or `signature`, no malformed
  placeholders) and fails loud.
- Templates fill locally from `{{key}}`. An empty optional field drops its line.
- `config.yaml` is validated once by `load_global_config`. `.env` holds the App Password.
- `slap.py doctor` checks `GMAIL_APP_PASSWORD`, sender fields, the database, the consumer
  domain list, and each campaign's résumé files. It checks and never installs.
- Dedup is derived from the log at stage time. An exact address match is a hard warning. A
  same-domain match is a soft one, skipped for the consumer domains in `consumer_domains.txt`.
  Both warn. The owner decides.

## Design rules

- One source of truth. Derived data is regenerated, never kept in parallel.
- Append-only events.
- Fail loud. Missing config, files or bad state stop with a clear message.
- Warn, don't block, except the hard rules above.
- One-recipient blast radius.
- Check, don't install.
- Probes that send may target only the owner's plus-tagged self-test inbox.

## Notable bugs found

Each of these became a regression test. For several, the test was confirmed to fail with the
fix reverted.

- **A SQLite connection shared across threads.** The dashboard first opened one connection at
  startup and used it in every route. Flask's test client runs on one thread, so the tests
  passed. A real server uses several threads, and a `sqlite3` connection is only valid on the
  thread that made it. It broke under real browser use. The fix is a connection per request.
  A slow test (`test_api_survives_real_concurrent_request_threads`) now starts a real threaded
  server on a socket and sends concurrent requests.
- **A migration that was not atomic.** Adding the `stopped` event type meant rebuilding the
  `events` table: rename, create, copy, drop. The first version mixed `conn.execute()` with
  `conn.executescript()`. `executescript()` commits any open transaction before it runs, even
  after an explicit `BEGIN`. A crash between the rename and the drop would have left the whole
  log in the renamed table and an empty new one that looked already migrated. The fix runs every
  step through `conn.execute()` inside one transaction. SQLite supports transactional DDL. A
  test forces a failure mid-migration with a `Connection` subclass and checks that the database
  returns unchanged.
- **A status column that a later event overwrites.** The Active Leads and reminder widgets
  asked whether `recipients.status` equals `'stopped'`. A reply or bounce arriving after the
  stop overwrote that column, so a stopped recipient reappeared as a live lead. Sends were never
  at risk, because the send queries admit only specific statuses. The display was wrong. The fix
  reads the log for a `stopped` event.
- **A batch write without per-recipient isolation.** `template-reload`'s write step had no
  exception boundary of its own, unlike every other per-recipient step. One staged file
  vanishing between preview and confirm would have aborted the writes for everyone else. It
  broke the one-recipient blast-radius rule. Each write is now isolated, and a test covers it.
- **A reload check that mixed up "nothing sent" and "nothing started".** (History: this was
  found in the GMass era.) `template-reload` only touches recipients with no `sent` event. A
  recipient whose GMass draft already existed had its first email locked into that draft, so a
  reload would have mixed old first-email text with new follow-up text. The guard still exists
  in `slap/reload.py`. Drafts no longer exist, so it can no longer trigger.

## Known limits

- **Gmail allows about 500 sends a day.** `schedule.daily_cap` stops a run at the cap and leaves
  the rest queued. The headroom includes an estimate of the follow-ups due that day.
- **No click tracking.** Plain SMTP has no equivalent, so slap does not track opens or clicks.
- **An auto-reply stops a sequence.** An out-of-office message threads onto your email like a
  real reply. The recipient becomes `replied` until the owner tags the reply OOO with a return
  date.
- **One MCP process per Claude Code session.** Per-chat memory (index sent, job description
  sent) lives in that process. A file lock keeps two sessions from queueing the same posting
  twice.
- **Replies older than the newest 300 inbox messages are missed.** The poll scans a bounded
  window so it stays fast. A reply that arrives, then sinks below 300 newer messages before the
  next poll, is not seen.
- **A crash between Gmail accepting a message and the `sent` event** would resend that
  recipient on the next run. The window is narrow.
- **The daily-cap count buckets by UTC date.** `runner.todays_sent_count` reads the date of the
  UTC timestamp. A send late in the evening local time can count toward the next day.
- **`slap.py domains` reads `consumer_domains.txt` from its default path**, not the configured
  one.
- **The dashboard uses Flask's development server.** That suits a localhost tool. It needs a
  real WSGI server before it faces anything beyond `127.0.0.1`.
- **One sender per install.** Dedup, cap and tracking assume one Gmail identity and one SQLite
  file.
