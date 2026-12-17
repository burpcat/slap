# Changelog

Newest first. Dates are commit dates. There are no version numbers.

## 2026-11-19: Cleanup and MCP checks

**Added**

- `slap_save_drop` returns `checks`: warnings from `slap/dropcheck.py`. It flags a number not
  found in `star.json`, its fixed facts or the job description, a banned phrase (an em dash,
  AI-isms, plus the owner's personal patterns from the private rules file), an `experience_*`
  bullet outside 15 to 30 words or without a number, and a money or hour figure without
  "about". Warnings only.
- The owner's personal writing rules (fixed facts, never-claim list, voice) live in a private
  `slap-rules.yaml` next to `star.json`, outside this public repo. `slap_capture` and
  `slap_application` return its `rules` as `writing_rules` once per chat, with the index; its
  `banned` patterns join the drop checks. A missing file is reported, not fatal.
- `slap_capture` and `slap_application` send the `star.json` index and the job description once
  per chat (per MCP server process). `include_index=true` and `include_jd=true` send them again.
- When an application has no résumé yet, those tools return `resume_suggestion`: a keyword count
  against the résumés in `star.json`. The owner still chooses.
- `slap_applied(followups=N)` queues only the first N follow-ups. `0` means the initial email only.
- The `slap-onboard` Claude skill covers first-time setup and adding a campaign. The `slap`
  skill was rewritten for the current tools.

**Removed** (each its own commit)

- **Redis cache.** The dashboard computes engagement, warm-but-silent, bounces and replies live
  from SQLite on each request. `POST /api/refresh` runs the IMAP reply and bounce poll and
  returns the counts. `slap.py sync` runs the same poll. `doctor` no longer checks Redis. The
  `redis_url` setting and the `redis` dependency are gone, and a leftover `redis:` block in
  `config.yaml` is ignored.
- **`slap.py init` and `slap.py onboard-campaign`.** Setup and new campaigns go through the
  `slap-onboard` skill. `doctor`, `send`, `runner`, `sync` and `plist` are unchanged.
- **The per-recipient LaTeX résumé path** (`slap/latex.py`, the compile loop, the one-page
  check). Only static PDF résumés remain. **Breaking:** `campaign.yaml` replaces
  `latex: {enabled, attachment_name}` with a top-level `attachment_name:`. A campaign that still
  has a `latex:` key fails to load with a message saying so. Also removed: the LaTeX option of
  `send custom` (the attachment menu is now pick, path or none), doctor's `xelatex` and `code`
  checks, and the archive-reuse recovery in `bounced`. A queued recipient staged by the old path
  now fails at send time.
- **`prompt-store/`.** Its prompts are merged into the field hints of the `recruiter`,
  `hiring-manager` and `founder` campaigns.

**Docs**

- `CLAUDE.md` rewritten for the MCP front end. CLI help text updated to drop GMass and LaTeX wording.

## 2026-11-13

- `slap_stars` leaves out the generated `permutations` from `star.json`, which were about 75%
  of the file.
- Fixed a double blank line in an email when an optional field was empty: the blank line before
  an empty stand-alone optional paragraph now goes with it.
- Added the owner's voice rules, fixed facts and never-claim list to the `slap` skill.

## 2026-11-05 to 2026-11-07: Claude Code (MCP) becomes the front end

Prep moves from pasting drops into `slap.py send` to Claude Code driving slap through an MCP
server, one application at a time. The send engine (queue, runner, SMTP and IMAP, follow-ups,
stop on reply) is unchanged. On 11-05 the work first added a Chrome extension panel. On 11-07 it
was removed and the MCP server took over its job.

**Added**

- `slap_mcp.py` (stdio) with seven tools: `slap_capture`, `slap_application`, `slap_save_drop`,
  `slap_applied`, `slap_profile`, `slap_save_answer`, `slap_stars`.
- The flow: capture a posting, save a drop, apply in the browser, then `slap_applied`. Only
  `slap_applied` queues, only for a posting the owner applied to, and at most once.
- **Leads** (`slap/leads.py`): a recipientless `lead` event type with stages `captured`,
  `details`, `drafted` and `applied`.
- `slap/outreach.py`: renders a lead's email and queues it under a file lock, so two Claude
  Code sessions cannot queue the same posting. It snapshots the applied résumé PDF and refuses
  to queue if the file changed since the owner applied. It refuses a contact that already has
  an unsent email.
- Companies dashboard page: one timeline per company, merging leads and reach-outs.
- The dashboard API refuses a non-localhost `Host` (DNS rebinding) and a foreign `Origin`
  (cross-site posts). Both get 403.
- Config: a campaign field `hint:`, `references_dir` (for `star.json`), a `profile:` section of
  form answers, and an optional `resumes:` in `campaign.yaml` (omitted means all `send_tags`).
  Answers saved through Claude go to `answers.yaml`.
- `skills/slap/SKILL.md`, the workflow skill.

**Removed**

- The Chrome extension, its local API routes, the `extension_id` setting and
  `slap.py plist --job dashboard`. The MCP server writes to `slap.db` directly, so the dashboard
  no longer has to stay running.

**Changed**

- The IMAP scan fetches its window in one batched request instead of one per message.
- Follow-up days count on the local calendar, not the UTC date of the first send.

## 2026-09-22

- **Fixed** `send --now` sweeping the whole follow-up backlog. `drain` takes `staged_only`, and
  `send --now` uses it to send only queued initial emails and skip the IMAP poll. The scheduled
  runner still drains everything due.
- **Fixed** pre-migration (GMass-era) recipients being selected for follow-ups on every drain.
  They have no `message_id`, so a follow-up cannot thread to them. `due_for_followup` now
  requires one.

## 2026-09-17 to 2026-09-18: GMass API replaced by Gmail SMTP and IMAP

slap stopped using the GMass API. It sends over Gmail SMTP and reads replies and bounces over
IMAP, with one Gmail App Password. The GMass version is on the `old/gmass` branch.

**Added**

- `slap/smtp.py`: one `send_message()` per recipient over `smtp.gmail.com:587`, with
  attachments and `In-Reply-To` and `References` headers.
- App-owned follow-ups: `queue.due_for_followup` selects the next due stage and
  `runner._send_followup` sends it threaded into the conversation. Before this, GMass fired the
  stages from its servers.
- `slap/imap.py`: `poll_replies` matches inbound `In-Reply-To` and `References` against the
  `Message-ID`s slap sent. `runner.drain` polls before selecting follow-ups, so a recipient who
  replied is never followed up. Follow-ups carry the full `References` chain (09-18).
- Bounce detection: `imap.poll_bounces` reads Gmail delivery-failure notifications and writes a
  `bounce` event, which stops the sequence.
- A `message_id` column on `events` and `recipients`, added by an additive migration.
- `probes/smtp_selfsend.py`: a guarded live test that sends only to the plus-tagged self-test
  address.

**Changed**

- `GMAIL_APP_PASSWORD` in `.env` replaces `GMASS_API_KEY`. `doctor` checks it.
- `POST /api/gmass/refresh` is now `POST /api/refresh` and runs an IMAP poll.
- Reply tagging, Stop and the LinkedIn gate no longer call a GMass unsubscribe. The local event
  alone halts the sequence.

**Removed**

- `slap/gmass.py` and its tests and probes.
- Click tracking, which plain SMTP cannot do. The `click` event type stays for old rows.

**Trade-offs**

- No click tracking. An auto-reply now stops a sequence until the owner tags it OOO.
- A narrow window remains between Gmail accepting a message and the `sent` event being saved.
- Gmail's cap of about 500 sends a day still applies.

## 2026-08

- **08-20.** Added `slap/stages.py`, the cadence arithmetic in one place. The Reach-outs table
  shows each recipient's stage and an estimate of the next send.
- **08-12.** Résumés moved to a central `docs/` folder, chosen by `send_tags`. Campaigns list
  the tags they offer under `resumes:`, and `send --resume TAG` forces one.
- **08-11.** Unified `send`: a bare `slap.py send` reads each drop's `campaign :` line, so one
  session can stage for any campaign. Added `doctor --prune-archive`, and fixed dangling
  symlinks leaking in `RESUME_ARCHIVE_DIR`.
- **08-07.** Fixed doubled paragraph spacing in follow-up emails.

## 2026-07: dashboard and tools (GMass era)

- **07-29.** The dashboard became a React single-page app served by Flask over a JSON API; the
  Jinja pages were removed. Added `send custom`, saved follow-ups and `remind`, the
  `interaction` event type (LinkedIn replied, followed up, remind), per-campaign colors, an
  `editor` setting, and a Commands reference page.
- **07-27.** Documented the macOS folder-protection outage in `LAUNCHD.md`.
- **07-24.** A dashboard warning for a runner that silently stopped firing.
- **07-17.** Per-recipient follow-up count at stage time and the `onboard-campaign` wizard
  (removed 2026-11-19). A Logs page and live per-recipient runner output.
- **07-15.** Multi-page dashboard. Stop outreach and reply tagging for active leads.
- **07-13 to 07-14.** Reach-outs page batch: status chips, bounce fixing, hide, click detail.
  Bounce and block reason text.
- **07-11.** `template-reload`.
- **07-10.** A Redis cache for dashboard data (removed 2026-11-19). Dashboard moved to port 5050
  to avoid macOS AirPlay on 5000.
- **07-08 to 07-09.** The all-campaigns Reach-outs page, résumé archive (`RESUME_ARCHIVE_DIR`),
  manual OOO marking with a resume date, and the signature moved into `config.yaml`. Fixed bounces never appearing because the
  dashboard did not poll GMass's `/blocks` endpoint.
- **07-07.** An interactive installer (`slap.py init`, removed 2026-11-19).
- **07-03.** Configurable `schedule.active_days`, `cleanup`, terminal colors, and fixes for
  three blockers: a drop parser that matched labels but not keys, staged sends to
  already-contacted recipients vanishing, and click tracking that never fired on plain text.

## 2026-07-02: First build

Phase 0 probes of the GMass API, then the 13-step build: project skeleton, config loader,
template engine, event store, GMass client, dedup, the paste-and-compile résumé loop, queue and
runner with launchd, OOO re-queue, dashboard and doctor preflight.
