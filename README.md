# slap

A personal cold job-outreach tool for one owner. It emails hiring contacts through your own
Gmail (SMTP), runs its own follow-up schedule, and stops following up when the contact
replies (IMAP). Every send, reply and bounce goes into one local SQLite file. A localhost
dashboard shows the status.

It is not multi-tenant and not a service. Each person runs their own copy with their own
Gmail account.

## Two ways to use it

| Front end | What you do |
|---|---|
| **Claude Code over MCP** (main path) | You paste a job posting into Claude Code. Claude drives `slap_mcp.py` one application at a time: it writes the email's field values, helps with the application form, and queues the email only after you say you applied. |
| **The CLI** | `slap.py send` stages a recipient from a pasted "drop" (`key : value` lines). Still supported. |

Both front ends feed the same queue. The unattended runner (`slap.py runner`, started by
launchd) sends the queued emails, then the follow-ups, and stops on a reply or bounce.

## Requirements

- macOS. The runner is scheduled with launchd.
- Python 3 with `venv` (the repo's own venv runs 3.14).
- A Gmail account with 2-Step Verification, for a Gmail App Password.
- Node.js and npm, once, to build the dashboard bundle.
- Claude Code, for the MCP front end.

## Setup

The `slap-onboard` Claude skill walks through all of this in chat. Ask Claude Code to "set up
slap". The manual steps:

1. Create the environment.
   ```
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. Copy `config.yaml.example` to `config.yaml` and fill it in: `sender`, `signature`,
   `personas`, `schedule`, `docs_dir`, `send_tags`, `references_dir`, `profile`, `editor`.
3. Copy `.env.example` to `.env` and set `GMAIL_APP_PASSWORD`. Create the password at
   <https://myaccount.google.com/apppasswords>. One password covers SMTP and IMAP.
4. Put each résumé PDF in `docs/`. Add one `send_tags` line per PDF. A tag is a short
   name such as `applied-ml`.
5. Set `references_dir` to the folder holding your `star.json` (the evidence Claude writes
   from). slap reads only that file.
6. Run the checks.
   ```
   .venv/bin/python slap.py doctor
   .venv/bin/python slap.py list
   ```
7. Install the runner (see [`LAUNCHD.md`](LAUNCHD.md)).
   ```
   .venv/bin/python slap.py plist > ~/Library/LaunchAgents/com.slap.runner.plist
   launchctl load ~/Library/LaunchAgents/com.slap.runner.plist
   ```
8. Connect Claude Code. Link the two skills and register the MCP server. Replace `<repo>`
   with the path to this checkout.
   ```
   ln -sfn <repo>/skills/slap ~/.claude/skills/slap
   ln -sfn <repo>/skills/slap-onboard ~/.claude/skills/slap-onboard
   claude mcp add --scope user slap -- <repo>/.venv/bin/python <repo>/slap_mcp.py
   ```
   Do not put `slap_applied` on the tool allowlist. Its permission prompt is your send
   confirm.
9. Optional, for the dashboard: `npm --prefix slap/frontend install`, then
   `npm --prefix slap/frontend run build`.

`config.yaml`, `.env`, `answers.yaml`, `campaigns/` and `docs/` are gitignored. Keep them
out of commits: this repo is public.

## Commands

Run them as `.venv/bin/python slap.py <command>`.

| Command | What it does |
|---|---|
| `doctor` | Preflight checks. `--prune-archive [--confirm]` removes dangling résumé-archive symlinks. |
| `list` | List campaigns and any that fail to load. |
| `send [campaign\|custom]` | Stage recipients from pasted drops. `--now` drains right after. `--resume TAG` forces a résumé. |
| `runner` | The unattended send, started by launchd. |
| `sync` | Poll IMAP for replies and bounces now. |
| `plist [--job runner\|sync]` | Print a launchd plist. |
| `dashboard` | Serve the dashboard on `127.0.0.1:5050`. |
| `remind RECIPIENT` | Queue a one-off follow-up (`--use SLUG`, `--new [--title T]`, `--list`). |
| `interaction RECIPIENT --channel linkedin-reply\|followed-up` | Record a LinkedIn reply (stops outreach) or reset the reminder timer. |
| `bounced` | Resend to a corrected address for bounced recipients. |
| `template-reload` | Re-render queued, unsent emails against the current templates. |
| `cleanup [--confirm] [--min-days-idle N]` | Delete stale staged PDFs (dry run by default). |
| `domains` | Print the contacts grouped by email domain. |
| `rebuild` | Rebuild the `recipients` cache from the event log. |

Day-to-day use is in [`USAGE.md`](USAGE.md).

## Campaigns

A campaign is a folder under `campaigns/<name>/`:

```
campaign.yaml    persona, cadence, attachment_name, fields, optional resumes and name_field
initial.txt      "Subject: ..." line, a blank line, then the body
stage1.txt ...   one follow-up body per cadence entry
```

slap finds campaigns by the presence of `campaign.yaml`. Templates use `{{key}}` for each
field and `{{signature}}` from `config.yaml`. The schema and an example are in
[`USAGE.md`](USAGE.md#campaigns).

## Testing

```
.venv/bin/python -m pytest -q
```

No test sends real mail. Anything under `probes/` that sends may target only the plus-tagged
self-test inbox and refuses every other address before a network call.

## More

- [`USAGE.md`](USAGE.md): the daily flow, campaigns, dashboard, replies.
- [`LAUNCHD.md`](LAUNCHD.md): the scheduler.
- [`ARCHITECTURE.md`](ARCHITECTURE.md): how it is built and why.
- [`CHANGELOG.md`](CHANGELOG.md): what changed.
- [`CLAUDE.md`](CLAUDE.md): working notes for Claude Code in this repo.
