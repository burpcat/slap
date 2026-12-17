"""A captured lead's reach-out email: rendered from its campaign's templates
plus the drop Claude wrote and the contact the owner gave, and staged ONLY
once the owner has applied (the hard rule of this flow).

Caller: slap_mcp's slap_applied, the only way anything stages. apply() is
idempotent per lead and serialised across processes by a file lock (every
Claude Code session runs its own MCP server), so the same posting can never
be staged twice.
"""
from __future__ import annotations

import fcntl
import hashlib
import shutil
from pathlib import Path

from slap import archive, doctor, domains, leads
from slap.config import ConfigError, discover_campaigns, load_campaign
from slap.queue import WORKDIR_ROOT, due_recipients, recipient_workdir, stage_recipient
from slap.templates import fill_template, merge_config_values

LOCK_FILE = ".stage.lock"  # inside WORKDIR_ROOT


class OutreachError(Exception):
    """Config/setup problem that stops a reach-out (fail loud)."""


def dedup_warnings(conn, global_config, recipient: str) -> list:
    try:
        consumer = domains.load_consumer_domains(Path(global_config.consumer_domains_file))
    except domains.DomainsError as e:
        raise OutreachError(str(e)) from e
    dedup = domains.check_recipient(conn, recipient, consumer)
    warnings = []
    if dedup.hard_warning:
        w = dedup.hard_warning
        warnings.append(f"Already contacted {recipient} (campaign {w.campaign}, {w.status}"
                        f"{', replied' if w.replied_at else ''})")
    for c in dedup.soft_warning_contacts or []:
        warnings.append(f"Same company domain: {c.recipient} (campaign {c.campaign}, {c.status})")
    return warnings


def campaign_options(global_config) -> list:
    """The campaigns a lead can use and their résumés.
    A campaign that doesn't load is listed with its error, not hidden."""
    options = []
    for name in discover_campaigns():
        try:
            camp = load_campaign(name, global_config)
        except ConfigError as e:
            options.append({"name": name, "error": str(e)})
            continue
        options.append({"name": name, "persona": camp.persona, "resumes": list(camp.resume_paths)})
    return options


def check_details(details: dict, global_config) -> None:
    """Campaign and résumé names checked against the real campaigns and
    send_tags before they're recorded on a lead (OutreachError on a bad one)."""
    campaign, resume = details.get("campaign"), details.get("resume")
    if campaign:
        if campaign not in discover_campaigns():
            raise OutreachError(f"unknown campaign {campaign!r} (options: {campaign_options(global_config)})")
        camp = campaign_for({"campaign": campaign}, global_config)
        if resume and resume not in camp.resume_paths:
            raise OutreachError(f"campaign '{camp.name}' doesn't offer résumé '{resume}' "
                                f"(offers: {list(camp.resume_paths)})")
    elif resume and resume not in global_config.send_tags:
        raise OutreachError(f"unknown résumé tag {resume!r} (known: {sorted(global_config.send_tags)})")


def campaign_for(lead, global_config):
    if not lead["campaign"]:
        return None
    try:
        camp = load_campaign(lead["campaign"], global_config)
    except ConfigError as e:
        raise OutreachError(str(e)) from e
    return camp


def drop_fields(camp) -> list:
    """The fields Claude writes. Email and the greeting name come from the
    lead's contact, so they're not part of the drop."""
    return [f for f in camp.fields if f.key not in ("email", camp.name_field)]


def render(lead, global_config) -> dict:
    """The email as it would be staged: {to, subject, body, followups,
    attachment, resume, missing}. `missing` names what still blocks staging
    (campaign, contact email, required drop fields)."""
    camp = campaign_for(lead, global_config)
    if camp is None:
        return {"missing": ["campaign"]}
    keys = {f.key for f in camp.fields}
    values = dict.fromkeys(keys, "")
    for key, captured in (("company", lead["company"]), ("role_catted", lead["role"].lower())):
        if key in keys:  # sensible defaults from the capture; the drop overrides them
            values[key] = captured
    values.update({k: v for k, v in lead["drop"].items() if k in keys})
    values["email"] = lead["contact_email"]
    if camp.name_field:
        values[camp.name_field] = lead["contact_name"] or values.get(camp.name_field) or "there"
    missing = [] if lead["contact_email"] else ["contact email"]
    missing += [f.key for f in drop_fields(camp) if not f.optional and not values.get(f.key, "").strip()]

    resume = lead["applied_resume"] or lead["resume"] or next(iter(camp.resume_paths), None)
    if resume not in camp.resume_paths:
        raise OutreachError(f"campaign '{camp.name}' doesn't offer résumé '{resume}' "
                            f"(offers: {list(camp.resume_paths)})")
    fill = merge_config_values(values, signature=global_config.signature)
    return {
        "to": lead["contact_email"], "campaign": camp.name, "resume": resume,
        "attachment": f"{camp.attachment_name} (résumé: {resume})",
        "subject": fill_template(camp.subject_template, fill, camp.fields),
        "body": fill_template(camp.body_template, fill, camp.fields),
        "followups": [{"day": d, "body": fill_template(b, fill, camp.fields)}
                      for d, b in zip(camp.cadence, camp.stage_bodies)],
        "missing": missing,
        "_camp": camp, "_values": values,
    }


def public(rendered: dict) -> dict:
    return {k: v for k, v in rendered.items() if not k.startswith("_")}


def suggest_resume(text: str, families: dict, tags: list) -> dict | None:
    """Zero-token résumé suggestion: count how many of each résumé's keywords
    and target roles (star.json `resumes`) appear in the posting. A hint for the
    owner, who still chooses. None when no offered résumé has keyword data."""
    # ponytail: substring keyword count; a mixed-family JD can score close, so `close` flags it
    t = text.lower()
    scores = []
    for tag in tags:
        fam = families.get(tag)
        if not fam:
            continue
        terms = list(dict.fromkeys(fam.get("keywords", []) + fam.get("target_roles", [])))
        hits = [k for k in terms if k.lower() in t]
        scores.append({"resume": tag, "score": len(hits), "matched": hits})
    if not scores:
        return None
    scores.sort(key=lambda s: -s["score"])  # stable: ties keep the campaign's résumé order
    best = scores[0]
    return {
        "suggested": best["resume"] if best["score"] else None,
        "close": len(scores) > 1 and scores[1]["score"] >= best["score"] - 1,
        "scores": scores,
        "avoid_for": families[best["resume"]].get("avoid_for", []),
    }


def apply(conn, global_config, lead_id: str, resume: str, *, to: str, acknowledge_warnings: bool = False,
          followups: int | None = None, workdir_root: Path = WORKDIR_ROOT) -> dict:
    """The owner applied with résumé `resume` (a send_tag): pin that PDF's
    bytes on the lead, then stage the reach-out to `to` if the drop and
    contact are ready. `to` must be the lead's contact, so the caller's
    confirm names the recipient. Returns {"status": ...}: staged |
    already_staged | incomplete (+missing) | busy (+reason) | needs_confirm
    (+warnings). Never stages twice, and snapshots the applied résumé's bytes
    so a later edit in docs/ can't change what the company receives.
    `followups` keeps only the first N of the campaign's follow-ups (None = all)."""
    lead = leads.get(conn, lead_id)
    if lead is None:
        raise OutreachError(f"unknown lead {lead_id!r}")
    if resume not in global_config.send_tags:
        raise OutreachError(f"unknown résumé tag {resume!r} (known: {sorted(global_config.send_tags)})")
    camp = campaign_for(lead, global_config)
    if camp and resume not in camp.resume_paths:
        raise OutreachError(f"campaign '{camp.name}' doesn't offer résumé '{resume}' "
                            f"(offers: {list(camp.resume_paths)})")
    if camp and followups is not None and not 0 <= followups <= len(camp.cadence):
        raise OutreachError(f"followups must be 0 to {len(camp.cadence)} for campaign '{camp.name}' "
                            f"(its schedule is {camp.cadence} days)")
    path = Path(global_config.docs_dir) / global_config.send_tags[resume]
    if not path.is_file():
        raise OutreachError(f"{path} not found")
    workdir_root.mkdir(parents=True, exist_ok=True)
    with open(workdir_root / LOCK_FILE, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # one MCP server process per Claude Code session
        leads.mark_applied(conn, lead_id, resume=resume, resume_sha256=_sha256(path))
        return _stage(conn, global_config, leads.get(conn, lead_id), to=to,
                      acknowledge_warnings=acknowledge_warnings, followups=followups, workdir_root=workdir_root)


def _stage(conn, global_config, lead, *, to, acknowledge_warnings, followups, workdir_root) -> dict:
    """apply()'s second half, under its lock."""
    if lead["staged_to"]:
        return {"status": "already_staged", "to": lead["staged_to"][0]}
    r = render(lead, global_config)
    if r["missing"]:
        return {"status": "incomplete", "missing": r["missing"]}
    if r["to"].lower() != (to or "").strip().lower():
        raise OutreachError(f"this reach-out goes to the application's contact {r['to']}, not {to!r}; "
                            f"check the contact with the owner")
    if r["to"] in {row["recipient"] for row in due_recipients(conn)}:
        return {"status": "busy", "reason": f"{r['to']} already has an unsent reach-out queued; "
                                            f"stage this one after that sends"}
    warnings = dedup_warnings(conn, global_config, r["to"])
    if warnings and not acknowledge_warnings:
        return {"status": "needs_confirm", "warnings": warnings, "email": public(r)}
    camp, values = r["_camp"], r["_values"]
    failures = [c for c in doctor.run_global_checks(global_config, conn) + doctor.run_campaign_checks(camp)
                if not c.ok]
    if failures:
        raise OutreachError("doctor preflight failed: " + "; ".join(f"{c.name}: {c.detail}" for c in failures))
    if not lead["applied_sha256"]:
        raise OutreachError("this application has no recorded résumé hash; record it again with slap_applied")
    # Snapshot the exact bytes you applied with, then verify the snapshot: the
    # runner reads this copy at send time, not docs/, which you may re-export.
    snapshot = recipient_workdir(camp.name, r["to"], root=workdir_root) / "applied-resume.pdf"
    shutil.copyfile(camp.resume_paths[r["resume"]], snapshot)
    if _sha256(snapshot) != lead["applied_sha256"]:
        snapshot.unlink()
        raise OutreachError(f"résumé file {camp.resume_paths[r['resume']]} changed since you applied; the email "
                            f"would attach a different PDF than the company got")
    n = len(camp.cadence) if followups is None else followups  # a prefix: stages keep their order
    stage_recipient(
        conn, campaign=camp.name, recipient=r["to"], persona=camp.persona, cadence=camp.cadence[:n],
        subject=r["subject"], body=r["body"], stage_bodies=[f["body"] for f in r["followups"]][:n],
        attachment_path=snapshot, attachment_name=camp.attachment_name,
        company=lead["company"], role=values.get("role_catted", lead["role"]),
        name=values.get(camp.name_field, "") if camp.name_field else "",
        archive_dir=archive.archive_dir_from_env(), field_values=values, workdir_root=workdir_root,
        extra_meta={"lead_id": lead["lead_id"], "resume": r["resume"]},
    )
    return {"status": "staged", "to": r["to"]}


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
