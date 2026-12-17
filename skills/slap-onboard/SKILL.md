---
name: slap-onboard
description: Set up slap (the owner's Gmail cold-outreach tool) from scratch, or add a new outreach campaign to it, by walking the owner through it in chat. Replaces the old `slap.py init` and `slap.py onboard-campaign` CLI wizards. Use when the owner says "set up slap", "install slap", "configure slap", "slap doctor is failing on config", "add a campaign", "new campaign", "new email template for slap", or "change a campaign's follow-ups".
---

# slap-onboard: setup and new campaigns

The repo is `/Users/avinash/dev/slap`. Run commands from there with `.venv/bin/python`. Go one step at a time: say what the step is for, do it (or tell the owner exactly what to type), then check it before moving on. Never print or echo a secret.

## A. First-time setup

### 1. Python environment
```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. `config.yaml`
Copy `config.yaml.example` to `config.yaml`, then fill it in with the owner, one section at a time:
- `sender`: the Gmail address slap sends from and the display name.
- `signature`: the block every email ends with (name, links, any PS).
- `personas`: keep `recruiter`, `hiring_manager`, `founder` unless the owner adds a campaign type.
- `schedule`: the daily fire window, the gap between emails, `daily_cap` (Gmail allows about 500), `active_days`.
- `docs_dir` and `send_tags`: one tag per résumé PDF (step 4).
- `references_dir`: the folder holding `star.json` (step 5).
- `profile`: the owner's standard form answers (name, contact links, location, work authorization, sponsorship) plus an `answers` bank. Claude answers application forms from this.

`config.yaml` is gitignored. Never commit it.

### 3. `.env` (the owner types the secret, not you)
1. Copy `.env.example` to `.env`.
2. The owner creates a Gmail App Password: Google Account → Security → 2-Step Verification on → App passwords.
3. The owner pastes it after `GMAIL_APP_PASSWORD=` in `.env` themselves. One password covers sending (SMTP) and reply detection (IMAP).

### 4. Résumés
- Put each résumé PDF in `docs/`, or symlink it there (`ln -s <pdf> docs/<tag>.pdf`).
- Add one `send_tags` line per PDF. Name each tag exactly like the résumé's key in `star.json` `resumes` and `resume_bullets` (`agentic-ai`, `agentic-systems`, `applied-ml`, `data-systems`), so Claude uses the matching wording.

### 5. Reference files
Set `references_dir` to the folder with `star.json`. Check: every `experiences` entry has `id`, `title` and `tags`; the top level has `fixed_facts` and `resumes`.

Then create `slap-rules.yaml` in the same folder, never in the repo (the repo is public). It holds the owner's private writing rules:
```yaml
rules: |
  **Fixed facts** ...
  **Never claim** ...
  **Voice** ...
banned:
  - pattern: '\bsome-claim\b'
    why: 'what to say instead'
```
`rules` goes to Claude once per chat with the star.json index; `banned` adds personal patterns to `slap_save_drop`'s checks. slap reads only these two files from the folder.

### 6. Check everything
```
.venv/bin/python slap.py doctor
.venv/bin/python slap.py list
```
Fix every FAIL before going on.

### 7. The runner (sends every morning, follows up, stops on replies)
```
.venv/bin/python slap.py plist > ~/Library/LaunchAgents/com.slap.runner.plist
launchctl load ~/Library/LaunchAgents/com.slap.runner.plist
```
After changing `schedule` in `config.yaml`, regenerate the plist, then `launchctl unload` and `load` it again. Optional: an hourly reply check with `slap.py plist --job sync` (see LAUNCHD.md).

### 8. Connect Claude Code
```
ln -sfn /Users/avinash/dev/slap/skills/slap ~/.claude/skills/slap
ln -sfn /Users/avinash/dev/slap/skills/slap-onboard ~/.claude/skills/slap-onboard
claude mcp add --scope user slap -- /Users/avinash/dev/slap/.venv/bin/python /Users/avinash/dev/slap/slap_mcp.py
```
Allowlist in `~/.claude/settings.json` (`permissions.allow`) the tools that can't send: `mcp__slap__slap_application`, `mcp__slap__slap_profile`, `mcp__slap__slap_stars`, `mcp__slap__slap_save_drop`. `slap_capture` and `slap_save_answer` only write slap's own records; allow them too if their prompts slow the owner down. Never allowlist `mcp__slap__slap_applied`: its prompt is the owner's send confirm.

### 9. A self-test
Capture a real posting with the contact `everythingforgenius+testmass1@gmail.com`, write the drop, say "I applied", approve `slap_applied`. After the next morning's run, check the email and its attachment, reply to it, and confirm no follow-up goes out after the reply.

## B. Add a campaign

A campaign is a folder `campaigns/<name>/` (gitignored, so it isn't backed up by git) with three kinds of file. Start by asking the owner: who receives it, how it should sound, the follow-up schedule in days, which résumés it offers, and the email text.

### `campaign.yaml`
```yaml
persona: hiring_manager          # must exist under personas in config.yaml
cadence: [2, 5, 8]               # follow-up days; one stageN.txt per entry
attachment_name: Your_Name_Resume.pdf   # the filename the recipient sees
resumes: [agentic-ai, applied-ml]    # send_tags it offers; omit for all
name_field: name                 # the greeting field, filled from the contact
fields:
  - { key: email, label: Email }               # required; filled from the contact
  - { key: name, label: Name }
  - { key: company_take, label: Company take, hint: "..." }
  - { key: signal, label: Signal, optional: true, hint: "..." }
```
- `email` must be a field. `campaign` is a reserved key. `latex` is no longer supported.
- `role_catted` and `company` default to the captured job; add them as fields if the template uses them.
- `optional: true` means an empty value drops its whole line.
- Every field Claude writes needs a `hint`: what it is, its length, where its facts come from, one RIGHT and one WRONG example, and the fixed sentence it sits in. The hints are the campaign's writing rules. Copy the style of `campaigns/hiring-manager/campaign.yaml`.

### `initial.txt` and `stageN.txt`
- `initial.txt`: first line `Subject: ...`, a blank line, then the body. `stage1.txt`, `stage2.txt`, ... are the follow-ups.
- Use `{{key}}` for each field; `{{signature}}` comes from `config.yaml`. Every `{{key}}` must be a field or `signature`.
- Put each optional field on its own line, so dropping it leaves a clean gap.
- Read the fixed text for AI-isms before saving: em dashes, "not just X, but Y", three-part lists, a colon before a reveal, filler words ("actually", "genuinely"), stock lines ("I hope this finds you well"). This text appears in every email.

### Check it
```
.venv/bin/python slap.py list
.venv/bin/python slap.py doctor
```
Then open a captured application with this campaign (`slap_capture ... campaign: <name>`) and read the `email_preview` with sample values before using it for real.

To change a schedule, edit `cadence` and add or remove `stageN.txt` files so the counts match. Emails already queued keep the text and schedule they were queued with.
