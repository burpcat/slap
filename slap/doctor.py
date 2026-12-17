"""Preflight checks (Build Order step 12). See SLAP_BUILD_PROMPT.md §11.

"Fail loud, check-don't-install" (CLAUDE.md): every check here verifies
existing system/config state — none of them install or modify a system
dependency. The ONE deliberate exception, called out explicitly in the
brief, is `consumer_domains.txt`: unlike a real system install
(left to the human), it's a small data file this project ships a canonical
default for, so a missing one is auto-seeded rather than failed loud (§11:
"seed default if missing").

Two check batteries:
- `run_global_checks()` — campaign-independent (API key, sender fields, DB
  reachable, consumer_domains.txt). Used by standalone `doctor`, `send`'s
  auto-preflight, and `runner.drain()`'s retry-then-run_failed path.
- `run_campaign_checks(campaign)` — the external-state half of "is this
  campaign usable" that `slap.config.load_campaign()` deliberately does NOT
  cover (its own docstring defers this to doctor): every offered résumé PDF exists. Used by standalone
  `doctor` (looped over every discovered campaign) and by `send`'s
  auto-preflight for the one target campaign. Deliberately NOT run at drain
  time — by the time a recipient is queued, its campaign already passed
  this check at `send` time and its attachment bytes are already baked into
  that recipient's staged.json; nothing about draining re-touches the live
  campaign.yaml or attachment files, so re-checking them there would be
  meaningless (and ambiguous — a drain batch can span multiple campaigns).
- `check_resume_archive()` — deliberately a THIRD, standalone check, never
  added to either battery above: `RESUME_ARCHIVE_DIR` must never be able to
  block a send or a drain (warn, don't block — see slap/archive.py), so it's
  wired into `print_report()` only, visible in the standalone `doctor`
  report but invisible to `send`'s auto-preflight
  and `runner.drain()`'s preflight-retry gate.
- `check_placeholder_resume(campaign)` (post-launch) — a
  FOURTH standalone check, same reasoning as `check_resume_archive()`: a
  static campaign's `attachment_file` still being the scaffolded placeholder
  PDF must warn, never block, so it's appended in `print_report()`'s
  per-campaign loop only, never inside `run_campaign_checks()`. Content-based
  (compares bytes against `slap.prompts.placeholder_pdf()`), so it keeps
  warning for as long as the placeholder is in place and clears itself the
  moment it's replaced — no dismiss flag to hand-maintain. Also called
  directly (not through doctor) from `slap.py::_prep_one_recipient`, so the
  warning shows at `send` time too, not just when `doctor` is run by hand.
- `check_editor()` (post-launch, `send custom`) — a FIFTH standalone check,
  same isolation as the two above: the configured `editor` command's binary
  must be on PATH, but only `send custom`/`remind --new` ever need it, so it's
  visible in `print_report()` yet never added to `run_global_checks()` (a
  missing editor must not block an unattended drain). `send custom` calls it
  directly to fail loud at the one moment it matters.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from slap import archive, smtp, tracking
from slap.config import CampaignConfig, GlobalConfig
from slap.prompts import placeholder_pdf

DEFAULT_CONSUMER_DOMAINS = [
    "gmail.com", "outlook.com", "yahoo.com", "icloud.com", "proton.me",
    "protonmail.com", "hotmail.com", "aol.com", "gmx.com", "live.com", "msn.com",
]


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


def check_api_key(global_config: GlobalConfig) -> CheckResult:
    """Verify the Gmail App Password is present in the environment (loaded from
    .env by python-dotenv). This single credential covers both SMTP sending and
    IMAP reply detection — it replaced GMASS_API_KEY in the SMTP migration.
    (Function name kept for now to limit the migration's blast radius across
    run_global_checks and its tests.)"""
    if not os.environ.get(smtp.PASSWORD_ENV, "").strip():
        return CheckResult(smtp.PASSWORD_ENV, False, "not set")
    return CheckResult(smtp.PASSWORD_ENV, True)


def check_sender_fields(global_config: GlobalConfig) -> CheckResult:
    if not global_config.from_email.strip() or not global_config.from_name.strip():
        return CheckResult("sender fields", False,
                            "sender.from_email and sender.from_name must both be set in config.yaml")
    return CheckResult("sender fields", True)


def check_db(conn=None) -> CheckResult:
    """Reuses an already-open connection when one's given (e.g. from
    runner.drain(), which is mid-run on its own conn) instead of opening a
    second one at the default cwd-relative path — avoids ever touching the
    wrong slap.db just to answer "is the DB reachable"."""
    try:
        if conn is not None:
            conn.execute("SELECT 1")
        else:
            probe = tracking.connect()
            probe.execute("SELECT 1")
            probe.close()
        return CheckResult("SQLite DB", True)
    except Exception as e:
        return CheckResult("SQLite DB", False, str(e))


def check_consumer_domains(global_config: GlobalConfig) -> CheckResult:
    path = Path(global_config.consumer_domains_file)
    if path.exists():
        return CheckResult("consumer_domains.txt", True)
    path.write_text("\n".join(DEFAULT_CONSUMER_DOMAINS) + "\n", encoding="utf-8")
    return CheckResult("consumer_domains.txt", True, "was missing — seeded the default list")


def run_global_checks(global_config: GlobalConfig, conn=None) -> list:
    return [
        check_api_key(global_config),
        check_sender_fields(global_config),
        check_db(conn),
        check_consumer_domains(global_config),
    ]


def check_editor(global_config: GlobalConfig) -> CheckResult:
    """Is the configured `editor` command's binary on PATH? (check-don't-install)

    Deliberately a STANDALONE check, never added to `run_global_checks()`: the
    editor is only ever needed by `slap.py send custom`/`remind --new`, never by
    a normal send or an unattended drain — putting it in the global battery
    would let a missing editor wrongly block `runner.drain()`. So it's shown in
    the standalone `doctor` report (`print_report`) for visibility, and
    `send custom` calls THIS function directly to fail loud at the one moment it
    actually matters (see `slap.py::cmd_send_custom`).

    Resolves only the FIRST token of the command (`"code --wait"` -> `code`), so
    a configured wait-flag doesn't defeat the PATH lookup."""
    binary = global_config.editor.split()[0]
    found = shutil.which(binary) is not None
    return CheckResult(f"editor ({binary})", found, "" if found else f"{binary} not found on PATH")


def check_attachment(campaign: CampaignConfig) -> list:
    results = []
    for tag, path in campaign.resume_paths.items():
        found = path.exists()
        results.append(CheckResult(f"resume '{tag}'", found, "" if found else f"{path} not found"))
    return results


def run_campaign_checks(campaign: CampaignConfig) -> list:
    return check_attachment(campaign)


def is_placeholder_pdf(path: Path) -> bool:
    """True iff `path` exists and its bytes are exactly the scaffold placeholder
    PDF (`slap.prompts.placeholder_pdf()`). Shared by check_placeholder_resume()
    (the doctor report) and slap.py::_prep_one_recipient (the live send-time warn
    on the chosen résumé) so both judge "still a placeholder" identically."""
    return path.exists() and path.read_bytes() == placeholder_pdf()


def check_placeholder_resume(campaign: CampaignConfig) -> list:
    """Is a static campaign's `attachment_file` still the exact scaffold
    placeholder PDF (`slap.prompts.placeholder_pdf()`) that campaign scaffolding writes when the owner hasn't
    supplied a real résumé yet? Content-based, not a dismissible flag: the file's own bytes are the one source of
    truth, so this keeps warning for as long as the placeholder is still in
    place and self-resolves the instant it's replaced — no separate
    acknowledgment state to hand-maintain.

    Deliberately a FOURTH standalone check, like `check_resume_archive()`
    above: sending with a placeholder résumé is exactly the
    kind of thing this app warns about rather than blocks (this must never become a
    hard gate) — so this is wired into `print_report()` only, NEVER into
    `run_campaign_checks()`, which `_run_doctor_or_exit` uses to gate every
    `send`/`drain` preflight. `slap.py::_prep_one_recipient` also calls this
    directly (a plain `display.warn`, not through doctor at all) so the
    warning is visible at `send` time too, every single recipient, for as
    long as the placeholder is still in place — not just when `doctor` is
    run by hand.

    Not applicable to a résumé file that doesn't exist at all (that's
    `check_attachment()`'s own job to flag, already covered elsewhere in the
    same report)."""
    results = []
    for tag, path in campaign.resume_paths.items():
        if not path.exists():
            results.append(CheckResult(f"resume placeholder '{tag}'", True,
                                       "not found — see resume check above"))
        elif is_placeholder_pdf(path):
            results.append(CheckResult(
                f"resume placeholder '{tag}'", False,
                f"{path} is still the placeholder PDF scaffolded — "
                f"replace it with your real résumé before sending to real recipients"
            ))
        else:
            results.append(CheckResult(f"resume placeholder '{tag}'", True))
    return results


def check_resume_archive() -> CheckResult:
    """RESUME_ARCHIVE_DIR (post-launch feature, slap/archive.py). Deliberately
    NOT folded into run_global_checks(): that battery gates every `send`/
    `runner.drain()` preflight, and a broken archive dir must never block a
    send (warn, don't block — see archive.py's own docstring). This check is
    wired into print_report() only, so it's visible in the standalone
    `doctor` report without ever being able to
    fail a send or a drain. A not-ok result here is rendered by print_report()
    as a yellow WARN (never a FAIL) and never gates doctor's exit code; the
    dangling-symlink case points the owner at `doctor --prune-archive`. The
    `ok` flag on the returned CheckResult is therefore informational only —
    callers must not fold it into a pass/fail gate."""
    archive_dir = archive.archive_dir_from_env()
    if archive_dir is None:
        return CheckResult(archive.ENV_VAR, True, "not set — résumé archiving is off")
    if not archive.is_valid_dir(archive_dir):
        return CheckResult(archive.ENV_VAR, False, f"{archive_dir} does not exist or isn't writable")
    broken = archive.find_broken_symlinks(archive_dir)
    if broken:
        names = ", ".join(p.name for p in broken)
        return CheckResult(archive.ENV_VAR, False, f"{len(broken)} broken symlink(s): {names}")
    return CheckResult(archive.ENV_VAR, True, str(archive_dir))


def print_check(result: CheckResult, *, indent: str = "") -> None:
    from slap import display
    if result.ok:
        suffix = f" ({result.detail})" if result.detail else ""
        display.success(f"{indent}{result.name}: OK{suffix}")
    else:
        display.error(f"{indent}{result.name}: FAIL — {result.detail}")


def print_report(global_config: GlobalConfig) -> bool:
    """Prints the full doctor report (global checks + every discovered
    campaign's checks) — shared by the standalone `doctor` command, so there's exactly one place that defines what
    the report looks like. Returns True if everything REQUIRED passed.

    Checks here deliberately printed-but-non-gating (never folded
    into the returned bool or `doctor`'s exit code):

    - check_resume_archive() renders as a yellow WARN (not a red FAIL) when
      the archive dir is broken/missing/has dangling symlinks — cosmetic
      staleness that already can't block a send (it isn't in
      run_global_checks()), and the broken-symlink case is self-fixable via
      `doctor --prune-archive`, so failing doctor's exit over it would be
      pure noise. Warn, don't block."""
    from slap import display
    from slap.config import ConfigError, discover_campaigns, load_campaign

    ok = True
    for result in run_global_checks(global_config):
        print_check(result)
        ok = ok and result.ok

    archive_result = check_resume_archive()
    if archive_result.ok:
        print_check(archive_result)
    else:
        # Visible but non-gating (never folded into `ok`), same reasoning as
        # the editor check below: a broken/missing archive dir is cosmetic staleness
        # that already can't block a send (check_resume_archive() isn't in
        # run_global_checks()), so it warns rather than failing doctor's exit.
        hint = ("  (run `slap.py doctor --prune-archive` to remove)"
                if "broken symlink" in archive_result.detail else "")
        display.warn(f"{archive_result.name}: WARN — {archive_result.detail}{hint}")

    # Visible but non-gating, same reasoning as check_resume_archive:
    # the editor is only needed by `send custom`, so a missing one must never
    # fail `doctor` for an owner who never uses that command (send custom itself
    # fails loud at the moment it's actually needed).
    print_check(check_editor(global_config))

    names = discover_campaigns()
    if not names:
        print("No campaigns found under campaigns/.")
    for name in names:
        try:
            campaign = load_campaign(name, global_config)
        except ConfigError as e:
            display.error(f"campaign '{name}': FAIL — {e}")
            ok = False
            continue
        # check_placeholder_resume() is appended here, NOT inside
        # run_campaign_checks() itself — that list is also what
        # _run_doctor_or_exit uses to gate every send/drain preflight, and a
        # placeholder résumé must never be able to block a send (see that
        # check's own docstring).
        campaign_results = run_campaign_checks(campaign) + check_placeholder_resume(campaign)
        campaign_ok = all(r.ok for r in campaign_results)
        if campaign_ok:
            display.success(f"campaign '{name}': OK")
        else:
            display.error(f"campaign '{name}': FAIL")
        for result in campaign_results:
            print_check(result, indent="  ")
        ok = ok and campaign_ok
    return ok
