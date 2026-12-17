# Using slap

Day-to-day use. Setup is in [`README.md`](README.md), the scheduler in
[`LAUNCHD.md`](LAUNCHD.md). Run CLI commands as `.venv/bin/python slap.py <command>`.

## The Claude Code flow (main path)

You work on one application at a time. The `slap` skill tells Claude how. Claude starts every
reply with `Working on <company> · <role>` so you always know which one is open.

### 1. Capture

Paste the posting (or its link and text) into Claude Code. Name the campaign, the résumé and
the contact. Claude calls `slap_capture`, which records the URL, job description, company and
role. Claude never picks the campaign, résumé or contact itself. It may suggest:

- A campaign from the contact's title: a recruiter or talent title suggests `recruiter`, a
  founder or CTO at a startup suggests `founder`, anyone else on the hiring team suggests
  `hiring-manager`.
- A résumé, from `resume_suggestion`: a keyword count of the posting against each résumé's
  target roles in `star.json`. You choose.

Capturing the same URL again updates the campaign, résumé or contact. An apply or
confirmation step of a posting URL maps to the same application.

`slap_capture` warns, and does not block, when you already contacted this person, someone on
the same company domain, or someone at the same company.

### 2. Evidence

Claude gets the `star.json` index (id, title, tags) once per chat, then fetches the 2 to 4
entries that fit the posting with `slap_stars`. Those entries are the only source of claims in
the email. Claude asks for the index and the job description again only if the chat lost them.

### 3. Drop and checks

Claude reads the campaign's `drop_fields` (each with a `hint`, its writing rule) and the
template, writes a value for each required field, and calls `slap_save_drop`. The call returns
the rendered email and `checks`:

| Check | Fires when |
|---|---|
| Unbacked number | A number is not in `star.json`, its fixed facts or the job description. |
| Banned phrase | An em dash, "not just X but Y", or an AI-ism such as "leverage" or "excited to". The list is `BANNED` in `slap/dropcheck.py`. |
| Bullet shape | An `experience_*` field is outside 15 to 30 words or has no number. |
| Missing "about" | A money or hour figure without "about" in front. |

Checks are warnings. Claude fixes each one and saves again, or tells you why one stays. The
latest drop wins until the email is queued. Saving never queues.

### 4. LinkedIn DM

After the drop, Claude writes a short DM for the same contact in chat. slap does not store or
send it.

### 5. Form help

Paste the application form's questions. Claude reads `slap_profile` (the `profile:` section of
`config.yaml` plus `answers.yaml`) and answers from it, then the job description and
`star.json`. It never answers self-identification, salary, legal or ID questions. Ask it to
save an answer (`slap_save_answer`) to reuse next time. `config.yaml` answers win over saved
ones.

### 6. "I applied"

Apply in your browser. Then tell Claude you applied and with which résumé. Claude calls
`slap_applied` with the `lead_id`, the résumé tag and `to` (the contact's address, so the
permission prompt names who gets the email). Approving that prompt is your send confirm.

| Status | Meaning |
|---|---|
| `staged` | Queued for the next runner fire. |
| `already_staged` | This posting already has a queued email. Nothing changed. |
| `incomplete` | A required drop field or the contact email is missing. Fix it and call again. |
| `busy` | That contact already has an unsent email waiting. Try after it sends. |
| `needs_confirm` | Duplicate warnings, shown to you. Claude calls again with `acknowledge_warnings: true` only if you say yes. |

`slap_applied` takes an optional `followups: N`: send only the first N follow-ups (`0` means
the initial email only). Say "just one nudge" or "no follow-ups" and Claude passes it.
Otherwise the campaign's full schedule runs.

What queueing does:

- Runs doctor's checks and the duplicate checks under a file lock.
- Copies the résumé PDF you applied with into `workdir/<campaign>/<recipient>/applied-resume.pdf`
  and checks its hash against the one recorded at apply time. If you re-exported the PDF in
  between, it refuses.
- Renders the email once and writes `staged.json` next to the PDF.

### 7. The runner sends

At the next fire, `slap.py runner` sends the queued email. Follow-ups go out later as replies
in the same thread, spaced by the campaign's `cadence` (days counted from the previous
stage). The runner checks IMAP for replies and bounces first. If someone replied, or their
address bounced, no more follow-ups go to them. If the reply check fails, that run sends no
follow-ups.

To send without waiting for the schedule, run `.venv/bin/python slap.py runner` by hand. It
exits on a day not in `active_days`, and otherwise waits for a random moment in the fire
window unless that moment has passed.

## The CLI flow

`slap.py send` stages recipients from pasted drops. Nothing sends until the runner fires or you
pass `--now`.

### Locked to one campaign

```
.venv/bin/python slap.py send recruiter
```

Paste a drop and end it with a line containing only `<<<EOF>>>`:

```
email : ada@example.com
name : Ada
company : Example Corp
role_catted : platform engineer
```

Each line splits on its first colon. The left side matches a field's `key` or `label`,
case-insensitive. Lines that match no field are ignored. Unmatched fields stay empty.

Per recipient, slap then:

1. Asks which résumé to attach when the campaign offers more than one (default is the first).
   `--resume TAG` skips the question.
2. Warns on duplicates and asks `Proceed anyway? [y/N]`. An exact-address match is a hard
   warning. Another person on the same company domain is a soft warning. Consumer domains
   (the list in `consumer_domains.txt`) never soft-warn.
3. On a soft warning, offers to reuse an archived résumé for that company (needs
   `RESUME_ARCHIVE_DIR`).
4. Asks how many follow-ups to send, `0` up to the campaign's count. The default is all.
5. Shows a preview and asks `Stage this send? [Y/n]`.

`--now` drains the newly queued initial emails right after staging. It does not send
follow-ups.

### Unified mode

```
.venv/bin/python slap.py send
```

Each drop names its campaign with a `campaign : recruiter` line, so one session can stage for
any campaign. A drop with a missing or unknown campaign is skipped and the session continues.
`campaign` is a reserved field name.

### One-off send

```
.venv/bin/python slap.py send custom
```

Asks for a recipient, opens your `editor` for the initial email (`Subject:` line, blank line,
body), then for each follow-up asks the day gap and opens the editor again. The attachment is a
PDF from the recipient's workdir folder, an absolute path, or none. It stages under the
reserved campaign `__custom__`. `--resume` does not apply.

## Campaigns

A campaign is a folder `campaigns/<name>/`, found by the presence of `campaign.yaml`.

```yaml
persona: hiring_manager        # must exist under personas in config.yaml
cadence: [2, 5, 8]             # days after the previous message; one stageN.txt per entry
attachment_name: Resume.pdf    # the filename the recipient sees
resumes: [applied-ml, data-systems]   # send_tags offered, first is the default; omit for all
name_field: name               # field that fills the greeting, from the contact's name
fields:
  - { key: email, label: Email }                  # required
  - { key: name, label: Name }
  - { key: company_take, label: Company take, hint: "One sentence, plain, no praise." }
  - { key: signal, label: Signal, optional: true, hint: "Only if something real fits." }
```

| Rule | Detail |
|---|---|
| Required keys | `persona`, `cadence`, `attachment_name`, `fields`. |
| `cadence` | Positive integers. The number of `stageN.txt` files must equal its length. |
| `fields` | Must include `email`. `campaign` is reserved. |
| `hint` | The writing rule for the field. Claude reads it through `slap_application`. Never rendered. |
| `optional: true` | An empty value drops the whole line that holds it, and the blank line before it if the line stood alone. |
| `resumes` | Each tag must exist in `send_tags`. |
| `latex` | Rejected. Only static PDFs are supported. |

`initial.txt` starts with `Subject: ...`, then a blank line, then the body. Use `{{key}}` for
each field and `{{signature}}` for the signature from `config.yaml`. Every `{{key}}` must be a
declared field or `signature`. `company` and `role_catted` fill from the captured job unless
the drop sets them. `slap.py list` shows what loads and why a campaign fails.

**Add a campaign** by asking Claude Code (the `slap-onboard` skill). It asks who receives the
email, the tone, the schedule and the résumés, writes the files, and runs `list` and `doctor`.
To change a schedule, edit `cadence` and add or remove `stageN.txt` files to match. Emails
already queued keep the text and schedule they were queued with, unless you run
`template-reload` (below, for unsent ones).

## Dashboard and replies

```
npm --prefix slap/frontend run build     # once, and after frontend changes
.venv/bin/python slap.py dashboard       # http://127.0.0.1:5050
```

The dashboard reads SQLite live. It needs `GMAIL_APP_PASSWORD` in `.env`. Its API refuses any
request whose `Host` is not localhost or whose `Origin` is a foreign page. Pages include Home,
Pipeline, Engagement, Campaigns, Reach-outs, Lifecycle, Companies, Logs and a Commands
reference. Its refresh action runs the IMAP reply and bounce poll.

Actions you can take on a recipient, in the dashboard or the CLI:

| Action | Effect |
|---|---|
| Tag a reply `real`, `not_interested` or `unreal` | Triage only. No sending changes. |
| Tag a reply **OOO** with a return date | Pauses the sequence. After that date the runner sends the next stage, then the rest on the campaign's gaps. |
| Stop outreach | Permanent halt for that recipient. |
| LinkedIn replied | Halts outreach (status `linkedin-gate`). One way. CLI: `interaction RECIPIENT --channel linkedin-reply`. |
| Mark followed up | Resets the reminder timer. CLI: `interaction RECIPIENT --channel followed-up`. |
| Remind | Queues a one-off follow-up, sent as a threaded reply at the next run. |
| Resend (bounced) | Stages the sequence again to a corrected address. |
| Hide (warm but silent) | Hides the recipient from that widget. |

**Auto-replies.** An out-of-office reply threads onto your message like a real reply, so it
stops the sequence. Tag it OOO with a return date to resume.

Other commands:

- `remind RECIPIENT --list` lists saved follow-up templates in `followups/`. `--use SLUG` sends
  one. `--new` opens your editor for a new body, and `--title "..."` also saves it as a template.
  Saved bodies are generic, so edit before reuse.
- `bounced` walks the bounced recipients, asks for a corrected address, and resends the full
  sequence after a `y`.
- `cleanup` lists staged PDFs safe to delete: bounced, or the cadence window has passed with no
  reply, and idle for `--min-days-idle` days (default 15). Replied, OOO-pending and never-sent
  recipients are kept, as are PDFs a live archive symlink points at. Add `--confirm` to delete.
- `template-reload` re-renders every queued, never-sent email against the current campaign
  files, shows a sample diff and asks before writing. Recipients it cannot reload are listed
  and saved to `template_reload_failures.json`.
- `rebuild` rebuilds the `recipients` cache from the event log. Run it if a dashboard count
  looks wrong.
- `domains` prints contacts grouped by email domain.

## The scheduler

The runner is a launchd job. Install, reload, the fire window, `active_days`, the optional
hourly `sync` job and troubleshooting are in [`LAUNCHD.md`](LAUNCHD.md). Gmail allows about 500
sends a day. `schedule.daily_cap` stops a run at that number and leaves the rest queued.

## Résumé archive

Set `RESUME_ARCHIVE_DIR` in `.env` to a folder. slap then adds a symlink named
`<company>-<role>-<date>.pdf` for every résumé it stages, so one folder lists everything you
sent. It is off when the variable is empty, and a broken folder only warns. Remove dangling
links with `doctor --prune-archive` (add `--confirm` to delete).
