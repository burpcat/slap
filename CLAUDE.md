# CLAUDE.md

Guidance for Claude Code working in this repository. The code is the source of truth; when this
file and the code disagree, trust the code and fix this file.

## What slap is

A personal cold job-outreach tool for one owner. It emails hiring contacts through the owner's own
Gmail (SMTP), runs its own follow-up schedule, and stops following up when the contact replies
(IMAP). Everything is recorded in one local SQLite file; a localhost dashboard shows status.

There are two front ends over the same engine:
- **Claude Code over MCP (main path).** `slap_mcp.py` exposes tools that Claude drives, one
  application at a time, guided by the `skills/slap` skill. Claude writes the email's field
  values; slap queues the email only after the owner says they applied.
- **The CLI.** `slap.py send` still stages a recipient from a pasted "drop" (`key : value` lines).
  All CLI commands stay supported.

The repo is **public** (github.com/burpcat/slap). Never commit `config.yaml`, `.env`,
`answers.yaml`, `campaigns/`, `docs/`, `legacy/`, `slap.db`, or anything with real recipients or
the owner's private writing. They are gitignored; keep them that way.

## Flow of one application (MCP)

1. `slap_capture`: the owner pastes a posting and names the campaign, résumé and contact. A `lead`
   event is written (keyed by `meta.lead_id`, derived from the URL).
2. `slap_application` / `slap_stars`: Claude gets the drop fields with hints, the template, and the
   star.json evidence. The index and the JD go out once per chat (per MCP process).
3. `slap_save_drop`: saves the field values, returns the rendered email plus `checks` from
   `slap/dropcheck.py` (unbacked numbers, banned phrases, bullet shape, missing "about"). Never queues.
4. The owner applies in the browser; `slap_profile` / `slap_save_answer` help with form questions.
5. `slap_applied`: the only tool that queues. It runs in `slap/outreach.py` under a file lock:
   checks (already queued, incomplete, busy contact, dedup warnings, doctor), snapshots the applied
   résumé PDF, renders the final text once, and writes a `queued` event plus a manifest
   (`workdir/<campaign>/<recipient>/staged.json`). Keep it off the allowlist: its prompt is the
   owner's send confirm.
6. `slap.py runner` (launchd, daily fire window): polls IMAP for replies and bounces first, sends
   due initial emails from the manifest, then follow-ups threaded as replies, stopping on a reply.

## Architecture

- **Event log is the truth.** `events` (append-only, never mutated) and a derived `recipients`
  cache rebuildable with `slap.py rebuild`. All timestamps UTC; local time only for display.
- **Queue = events.** Staging writes a `queued` event; the stateless runner asks "what's due?"
  and writes `sent` / `send_failed` / `run_failed`. Follow-up timing: `slap/stages.py`,
  selection: `slap/queue.py` (`due_for_followup`), sending: `slap/runner.py`.
- **Stop-on-reply at fire time.** `runner.drain` ingests replies before selecting follow-ups. If
  the reply poll fails, that drain sends no follow-ups. This is the one hard correctness rule.
- **Send once.** `smtp.send_message` is one call; a failed send stays queued and is retried.
  Threading uses `In-Reply-To` / `References` on the stored `message_id`.
- **Bounces** come from Gmail DSNs over IMAP (`imap.poll_bounces`) and stop the sequence.
- **Dashboard** (`slap.py dashboard`, Flask on 127.0.0.1:5050, React SPA in `slap/frontend/`,
  built with `npm --prefix slap/frontend run build`) reads engagement live from SQLite. The local
  API only admits localhost.

## Campaigns and references

- `campaigns/<name>/` is auto-discovered (gitignored): `campaign.yaml`, `initial.txt`
  (`Subject:` line, blank line, body), `stage1.txt`…`stageN.txt`. Live ones: `recruiter`,
  `hiring-manager`, `founder`.
- `campaign.yaml`: `persona` (must exist in config `personas`), `cadence` (days; length must
  equal the stage count), `attachment_name`, `fields` (must include `email`; `campaign` is
  reserved), optional `resumes` (send_tags; omitted = all), `name_field`. Each field Claude
  writes carries a `hint` (its writing rule). `latex:` is rejected (that path was removed).
- Templates fill locally from `{{key}}`; `{{signature}}` comes from config. An empty
  `optional: true` field drops its whole line (and the blank line before a stand-alone one).
- Résumés: PDFs in `docs_dir` (`docs/`), named by `send_tags` that match star.json's résumé keys
  (`agentic-ai`, `agentic-systems`, `applied-ml`, `data-systems`).
- `references_dir` points at the owner's reference folder; slap reads only `star.json` from it
  (`experiences[]` with `id`/`title`/`tags`, plus `fixed_facts` and `resumes`). `slap_stars`
  drops the generated `permutations`.

## Design rules ("iron")

- **One source of truth.** Derived data is regenerated, never maintained in parallel.
- **Append-only events.** Never update or delete an event row.
- **Fail loud.** Missing config, files or bad state stop with a clear message.
- **Warn, don't block.** Risky actions warn and proceed on the owner's explicit confirm. The
  hard rules: nothing queues for a posting the owner didn't apply to, a posting queues at most
  once, and follow-ups stop on a reply.
- **One-recipient blast radius.** A failure affects at most one recipient and never double-sends.
- **Check, don't install.** `doctor` verifies dependencies; nothing auto-installs.
- **Self-send only in probes.** Anything in `probes/` that sends may target only the owner's
  plus-tagged inbox (`everythingforgenius+testmass{N}@gmail.com`) and must refuse any other
  address before a network call.

## Commands

```
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q                         # full suite
.venv/bin/python -m pytest -q tests/test_mcp_server.py -k followups   # one test
.venv/bin/python slap.py doctor                        # preflight (also runs before send/drain)
.venv/bin/python slap.py list                          # campaigns and load errors
.venv/bin/python slap.py dashboard
.venv/bin/python slap.py runner                        # what launchd runs (see LAUNCHD.md)
```
Other CLI commands: `send`, `domains`, `rebuild`, `interaction`, `remind`, `template-reload`,
`sync` (IMAP reply/bounce poll), `plist`, `cleanup`, `bounced`.

MCP server: `claude mcp add --scope user slap -- <repo>/.venv/bin/python <repo>/slap_mcp.py`.
Skills live in `skills/slap` (outreach workflow) and `skills/slap-onboard` (setup and new
campaigns), symlinked into `~/.claude/skills/`.

## Config and secrets

- `config.yaml` (from `config.yaml.example`): `sender`, `signature`, `personas`, `schedule`
  (fire window, delays, `daily_cap` about 500, `active_days`), `tracking`, `docs_dir`,
  `send_tags`, `references_dir`, `profile` (form answers), `editor`.
- `.env`: `GMAIL_APP_PASSWORD` (one Gmail App Password for SMTP and IMAP); optional
  `RESUME_ARCHIVE_DIR`.
- Form answers the owner saves through Claude go to `answers.yaml`; config's own answers win.

## Working conventions

- One commit per task, staging only that task's files; message `<type>: <what changed>`.
  No `Co-Authored-By` trailer in this repo. Never push without the owner asking.
- Tests must stay green; add or update a test with every behavior change.
- Update `CHANGELOG.md` for user-visible changes.
