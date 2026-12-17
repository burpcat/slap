"""Mechanical checks on a drop before it's saved: warnings, never a block.

The skill tells Claude how to write; this checks what it wrote. Three checks:
- numbers: every number Claude wrote must appear in the evidence (star.json
  facts and wording, the fixed facts, or the job description);
- banned: em dashes and AI-isms (BANNED below), plus the owner's personal
  never-claim patterns, passed in from the private rules file (extra_banned);
- shape: experience bullets are 15 to 30 words and carry a number, and money
  and hour figures say "about".

BANNED is the one copy of the generic banned-phrase list; the slap skill points here.
Personal patterns stay out of this public repo (slap-rules.yaml next to star.json).
"""
import re

# Fields Claude doesn't author freely, or whose numbers aren't claims:
# contact/capture values, the owner's own founder note, and the 90-day fork.
SKIP_KEYS = {"email", "name", "role_catted", "company", "note", "question_a", "question_b"}

# (pattern, why) — matched case-insensitively against each field value.
BANNED = [
    (r"—", "em dash; use a period or a comma"),
    (r"\bnot (just|only)\b[^.]*\bbut\b", '"not just X, but Y"'),
    (r"\bimmune\b|\bbulletproof\b", "an absolute; say what was measured"),
    (r"\bleverag(e|ed|es|ing)\b", '"leverage"'),
    (r"\bspearhead(ed|s|ing)?\b", '"spearheaded"'),
    (r"\butili[sz](e|ed|es|ing)\b", '"utilize"'),
    (r"\brobust\b", '"robust"'),
    (r"\bseamless(ly)?\b", '"seamless"'),
    (r"\bcutting[- ]edge\b", '"cutting-edge"'),
    (r"\bsynerg(y|ies)\b", '"synergy"'),
    (r"\bdelv(e|es|ing)\b", '"delve"'),
    (r"\btestament\b", '"testament"'),
    (r"\bpassionate about\b", '"passionate about"'),
    (r"\b(excited|thrilled) to\b", '"excited to"'),
    (r"\bresonat(e|es|ed)\b", '"resonated"'),
    (r"\bi hope this\b", '"I hope this finds you well"'),
    (r"\bas (your|the) (jd|job description|posting) (mentions|says|notes)\b", "echoes the posting"),
]

NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s?(?:%|[kKmM]\b|x\b|\+)?")
MONEY = re.compile(r"\$\d[\d,]*(?:\.\d+)?\s?[kKmM]?")
HOURS = re.compile(r"\b\d[\d,]*\+?\s+(?:\w+\s+)?hours?\b", re.I)


def _norm(token: str) -> str:
    return token.replace("$", "").replace(",", "").replace(" ", "").lower()


def _evidence_text(evidence: str) -> str:
    return _norm(evidence)


def check_drop(values: dict, *, evidence: str, extra_banned: list = ()) -> list:
    """Warnings ("field: problem") for a drop. `values` maps field key to the
    value Claude wrote; `evidence` is all text a number may come from (star.json
    entries and fixed facts, plus the job description); `extra_banned` adds
    (pattern, why) pairs to BANNED."""
    corpus = _evidence_text(evidence)
    out = []
    for key, value in values.items():
        if key in SKIP_KEYS or not value:
            continue
        for pattern, why in [*BANNED, *extra_banned]:
            if re.search(pattern, value, re.I):
                out.append(f"{key}: {why}")
        for m in NUMBER.finditer(value):
            token = _norm(m.group().strip())
            core = token.rstrip("%kmx+")
            if len(core) > 1 and token not in corpus and core not in corpus:
                out.append(f'{key}: "{m.group().strip()}" is not in star.json, the fixed facts or the JD')
        for m in list(MONEY.finditer(value)) + list(HOURS.finditer(value)):
            if not value[max(0, m.start() - 6):m.start()].lower().endswith("about "):
                out.append(f'{key}: "{m.group().strip()}" needs "about" in front')
        if key.startswith("experience_"):
            words = len(value.split())
            if not 15 <= words <= 30:
                out.append(f"{key}: {words} words; keep it to 15 to 30")
            if not re.search(r"\d", value):
                out.append(f"{key}: no number")
    return out
