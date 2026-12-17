"""Drop parsing + local {{key}} template fill (Build Order step 4).

See SLAP_BUILD_PROMPT.md §4 for the exact drop-parser and fill semantics,
preserved from the owner's prior tool. Templates are guaranteed by
slap.config.load_campaign to reference only known field keys (that check
lives there, once — see extract_placeholder_keys), so fill_template does not
re-validate that itself.
"""
from __future__ import annotations

import re

PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")
# Any {{...}} at all, including malformed ones the well-formed regex above
# would silently miss (a stray space, a hyphenated key, ...).
ANY_PLACEHOLDER_RE = re.compile(r"\{\{([^{}]*)\}\}")

# {{key}}s that are constants from config.yaml, not per-recipient drop
# values — currently just the email signature (post-launch feature: moving
# the sign-off out of every template into one place). Referenced by
# slap.config.load_campaign()'s placeholder-vs-field validation (so a
# template can use {{signature}} without campaign.yaml having to declare a
# fake "signature" drop field) AND by merge_config_values() below, which is
# what actually supplies the value at fill time — keep both in sync if a
# second config-sourced constant is ever added.
CONFIG_SOURCED_KEYS = {"signature"}


def extract_placeholder_keys(text: str) -> set:
    return set(PLACEHOLDER_RE.findall(text))


def find_malformed_placeholders(text: str) -> set:
    """{{...}} whose inside isn't a plain \\w+ key. fill_template only
    substitutes (and load_campaign's placeholder-key guard only checks)
    well-formed {{key}} placeholders, so a malformed one would otherwise
    survive verbatim, unfilled, into a sent email."""
    return {m for m in ANY_PLACEHOLDER_RE.findall(text) if not re.fullmatch(r"\w+", m)}


def parse_drop(text: str, fields: list) -> dict:
    """Parse a pasted 'Label : value' (or 'key : value') drop into {field.key: value}.

    - split each line on the FIRST colon only (line.partition(':'))
    - strip exactly one separator space after the colon, preserve the rest
    - colon-less lines are ignored
    - each line's left-hand side is matched, case-insensitively, against
      EITHER a field's `label` (the human-readable name, e.g. "Recruiter
      name") OR its `key` (the internal snake_case identifier, e.g.
      "recruiter_name") — a drop can be typed either way. `key` is checked
      first: for a single-word field (e.g. `key: company, label: Company`)
      the two coincide anyway, but where they diverge (any multi-word label)
      matching label-only would silently default a real field to empty
      whenever the drop was typed with the key instead — exactly the
      real-world case this fixes.
    - lines matching neither a known label nor key are ignored
    - fields never matched in the drop default to '' (missing keys default empty)
    - paste-only: no interactive field-by-field entry
    """
    by_key = {f.key.lower(): f.key for f in fields}
    by_label = {f.label.lower(): f.key for f in fields}
    values = {f.key: "" for f in fields}
    for line in text.splitlines():
        label_raw, sep, value_raw = line.partition(":")
        if not sep:
            continue
        lookup = label_raw.strip().lower()
        key = by_key.get(lookup) or by_label.get(lookup)
        if key is None:
            continue
        values[key] = value_raw[1:] if value_raw.startswith(" ") else value_raw
    return values


def fill_template(text: str, values: dict, fields: list) -> str:
    """Fill {{key}} placeholders locally (not GMass merge).

    A line referencing an optional field whose value is empty is dropped
    entirely. When that line is a paragraph on its own (blank line before
    and after, or the end), the blank line before it goes too, so the email
    never shows a double gap. All other placeholders are substituted from
    `values`.
    """
    optional_keys = {f.key for f in fields if f.optional}
    lines = text.splitlines()
    out_lines = []
    for i, line in enumerate(lines):
        keys_in_line = PLACEHOLDER_RE.findall(line)
        if any(k in optional_keys and values.get(k, "") == "" for k in keys_in_line):
            standalone = out_lines and out_lines[-1] == "" and (i + 1 == len(lines) or lines[i + 1] == "")
            if standalone:
                out_lines.pop()
            continue
        out_lines.append(PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], line))
    return "\n".join(out_lines)


def merge_config_values(values: dict, *, signature: str) -> dict:
    """The one place drop-parsed `values` and config-sourced constants (see
    CONFIG_SOURCED_KEYS) combine into a single fill context — fill_template()
    itself never needs to know or care whether a given {{key}} came from
    this recipient's pasted drop or from config.yaml's `signature`; it just
    fills whatever's in the dict it's handed. This is the one seam any
    future config-sourced constant should be added through, rather than
    scattering `{**values, "new_key": ...}` merges across call sites.

    `values` is returned untouched (a new dict is built) — callers that
    still need the original drop-only values afterward (e.g. slap.py reads
    values.get("company", ...) again after this call, for the résumé
    archive) are unaffected."""
    return {**values, "signature": signature}
