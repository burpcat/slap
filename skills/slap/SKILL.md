---
name: slap
description: Cold job outreach through the slap MCP server, one application at a time. Capture a job posting the owner pastes, write the reach-out email's field values (the "drop") in the owner's voice from star.json evidence, write a short LinkedIn DM, help answer the application form, and record the application once the owner submits it, which queues the email. Use when the owner pastes a job posting or link, names a contact to email, says "capture this job", "write the drop", "help with this application's questions", "I applied", or mentions slap.
---

# slap: one application at a time

You prepare the outreach. You never send anything. slap queues the email only after the owner says they submitted the application and approves `slap_applied`; its unattended runner sends it the next morning and stops follow-ups when the contact replies.

## Scope rules
- Work on ONE application. Start a new posting with `slap_capture`; anything else starts with `slap_application` (no `lead_id` = the application the owner touched last).
- First line of every reply: `Working on <company> · <role>`.
- Don't list, compare or bring up other applications unless the owner asks.
- The owner picks the campaign, the résumé and the contact. You may suggest; you never decide.

## 1. Capture the posting
1. Call `slap_capture` with `url`, `jd` (the description verbatim, never summarised), `company`, `role`, and whatever the owner named of `campaign`, `resume`, `contact_email`, `contact_name`.
2. **Campaign** (ask if not named). Suggest one from the contact's title: recruiter or talent title → `recruiter`; founder, CEO or CTO at a startup → `founder`; anyone else on the hiring team → `hiring-manager`.
3. **Résumé** (ask if not named). The result's `resume_suggestion` is a keyword count against each résumé's target roles. Show the suggested résumé, its matched words, the runner-up when `close` is true, and any `avoid_for` that fits this job. The owner chooses.
4. Record the owner's answers by calling `slap_capture` again with the same `url` and no `jd`.
5. Show any `warnings` (already contacted, same company) before going on. They warn; they don't block.

## 2. Gather the evidence
- `slap_capture` / `slap_application` return the star.json index (`stars`: id, title, tags) **once per chat**. Later calls say it was already sent; call `slap_application(include_index=true)` if you no longer have it. The JD works the same way (`include_jd=true`).
- Choose 2–4 entries that fit the JD, preferring ones on the owner's chosen résumé (their `resume_bullets` has that résumé's key). Fetch them with `slap_stars`. They are your only source of claims.

## 3. Write the drop
1. From the application read `drop_fields` (key, label, hint, optional), `template` (the fixed text around the fields) and the current `drop`.
2. Write a value for every required field, following its `hint` exactly. Leave an optional field empty when nothing real fits; its line is dropped. Never change the fixed text; you only fill the gaps.
3. Show the values in chat, then call `slap_save_drop`. It returns the rendered `email`, the `status`, and `checks`.
4. **`checks` are warnings from code**: a number not found in star.json, the fixed facts or the JD; a banned phrase; an experience bullet outside 15–30 words or without a number; a money or hour figure without "about". Fix each one and save again. If one should stay, say which and why.
5. To revise, save again; the latest drop wins until the email is queued. Saving never queues anything.

## 4. Write the LinkedIn DM
After the drop is saved, write one DM for the same contact and show it in chat (slap doesn't store or send it):
- Under 300 characters, aiming for 250–280. State the count: `LinkedIn DM (NNN chars):`.
- Shape: a warm opener with their first name, why you're reaching out about the role at the company, then a soft close ("happy to be pointed elsewhere").
- Draw only from the role, the company, the name and the signal. No experience bullets, no numbers.
- `recruiter`: keep the "saw your post" framing if the owner came from their post. `founder` and `hiring-manager`: you may echo `company_take_short` in a few words.
- The writing rules below apply.

## 5. Help with the application form
When the owner pastes form questions:
1. Call `slap_profile` for their standard answers (`fields`) and answer bank (`answers`).
2. Answer from the profile first, then the JD and `slap_stars` entries. For a choice question, answer with one option, verbatim.
3. Never answer self-identification (gender, race, veteran, disability), salary, or legal or ID questions.
4. Save an answer for reuse with `slap_save_answer` only when the owner asks.

## 6. Record the application
Only when the owner says they submitted it, call `slap_applied` with the `lead_id`, the résumé tag they uploaded (ask if unsure), and `to` (the contact's email). Its permission prompt is the owner's send confirm. If the owner asked for fewer follow-ups ("just one nudge", "no follow-ups"), pass `followups` (0 = initial email only); otherwise omit it.

| Status | What to do |
|---|---|
| `staged` | Queued for the next morning's run. Say who it goes to. |
| `already_staged` | Nothing changed; a posting is emailed once. |
| `incomplete` | Say what's missing (a drop field or the contact email), fix it, call again. |
| `busy` | That contact already has an unsent email waiting. Try after it sends. |
| `needs_confirm` | Show the warnings. Call again with `acknowledge_warnings: true` only if the owner says yes. |

## Register by campaign
- `recruiter`: short and proof-first, readable at volume. One light personal touch (the signal), no opinion.
- `hiring-manager`: direct and a little informal, ending on a real question. For a large or enterprise company keep the structure but use a more formal, measured register.
- `founder`: warm, curious, founder to founder. Show real homework about the product. No startup slang, no corporate-speak, no "I may not have X but" framing. The founder note is the owner's own words: fix grammar only.

## Writing rules

**The owner's private rules come first.** `slap_capture` / `slap_application` return `writing_rules` with the star.json index, once per chat: the owner's fixed facts, never-claim list, figure rules and voice. They live in `slap-rules.yaml` next to star.json, outside this public repo. Follow them over anything below. If it says `none: ...`, tell the owner the rules file is missing before writing a drop. Call `slap_application(include_index=true)` if you no longer have them.

**Claims**
- Only from `slap_stars` entries, the profile, and the fixed facts in `writing_rules`. Never invent a metric, employer, tool or credit.
- Start a bullet from the entry's `resume_bullets[<résumé tag>]`; if that's empty, use another résumé's wording; use `variants.business` for a non-technical reader.
- Keep `credit` honest: `shared` and `led` work never reads as solo.
- Money and hour figures always take "about". Never add savings together.

**Voice**
- Short, plain sentences, one idea each. The problem first, then the fix.
- Conversational but exact. Contractions are fine. Bullets start with a verb and drop the "I".
- One exact number per point, said the way the résumé says it.

**No AI-isms** (`slap_save_drop`'s checks enforce the word list; the list lives in `slap/dropcheck.py`)
- Structure: no em dashes, no "not just X, but Y", no three-part lists, no colon before a reveal, no perfectly parallel clauses.
- Words: no leverage, spearheaded, utilize, robust, seamless, cutting-edge, synergy, delve, testament, "passionate about", "excited to", "resonated".
- Tone: no "I hope this finds you well", no praise that fits any company, no filler intensifiers ("actually", "genuinely", "truly"), no hedging.
- Meta: never narrate the email or echo the posting ("as your JD mentions"), no self-labels ("I'm a builder at heart").
