"""Licence gate for the scout: classify a repo's licence before it becomes an idea or a skill. Stdlib only.

    licence_verdict(spdx, text=None) -> {"verdict", "category", "spdx", "reason", "source"}

verdict is one of:
  ok          permissive licence: ideas, skills and code are fine
  ideas-only  copyleft, source-available, non-commercial or no licence: learn the technique, never copy code
  block       the licence excludes AI use or Anthropic/Claude: never an idea or a skill
  review      GitHub could not identify it (NOASSERTION) and the text did not settle it

Text rules run block first, because a licence like MITNC ("MIT + NO CLAUDE") contains the full MIT grant.
"""
import re

VERDICTS = ("ok", "ideas-only", "block", "review")

# --- block: the licence excludes AI use or an AI party ------------------------------------------
BLOCK_MARKERS = re.compile(r"LicenseRef-MITNC|\bNO CLAUDE\b", re.I)
EXCLUSION = re.compile(r"\bexclud\w*|\bprohibit\w*|\bno (?:license|licence|rights?)\b.{0,40}\bgranted\b"
                       r"|\breserv\w* .{0,20}\bagainst\b|\bnot permitted\b|\bmay not be used\b", re.I)
# "AI" only in capitals, so the word "ai" in other languages or identifiers does not count
AI_PARTY = re.compile(r"\banthropic\b|\bclaude\b|\bopenai\b|\bartificial intelligence\b|(?-i:\bA\.?I\b\.?)|\bLLMs?\b"
                      r"|\bmachine learning\b|\btext and data mining\b|\btrain\w*", re.I)
WINDOW = 200

# --- ideas-only: restrictions that rule out copying code ------------------------------------------
_NC = r"(?<!commercial or )\bnon-?commercial\b"  # the Unlicense says "commercial or non-commercial"
NON_COMMERCIAL = re.compile(_NC + r"|\bBY-NC\b", re.I)
SOURCE_AVAILABLE = re.compile(r"\bPolyForm\b|\bBusiness Source\b|\bCommons Clause\b|\bmay not (?:sell|sublicense|resell)\b"
                              r"|\b(?:hosted|managed) service\b|\bcommunity licen[cs]e\b", re.I)
PROPRIETARY = re.compile(r"\bproprietary\b", re.I)
ALL_RIGHTS = re.compile(r"\ball rights reserved\b", re.I)
# copyleft text: share-alike terms, checked before "proprietary" because the GPL's own text uses that word
COPYLEFT_TEXT = re.compile(r"\bShare-?Alike\b|\bBY-SA\b|\bGNU (?:Affero |Lesser )?General Public License\b"
                           r"|\bMozilla Public License\b|\bEclipse Public License\b", re.I)
GRANTED = re.compile(r"permission is hereby granted|licensed under|redistribution and use in source and binary forms", re.I)

# --- ok: the core grant of a permissive licence ----------------------------------------------------
GRANTS = (
    ("MIT", re.compile(r"permission is hereby granted, free of charge", re.I)),
    ("Apache-2.0", re.compile(r"apache license,? version 2\.0", re.I)),
    ("BSD", re.compile(r"redistribution and use in source and binary forms, with or without modification, are permitted", re.I)),
    ("ISC", re.compile(r"permission to use, copy, modify, and(?:/or)? distribute this software for any purpose", re.I)),
    # CC0's own legal code, not a mention of it: every CC 4.0 licence names "the CC0 Public Domain Dedication"
    ("CC0", re.compile(r"\bCC0 1\.0 Universal\b(?=.*\b(?:waive\w*|dedicat\w*))", re.I)),
    ("Unlicense", re.compile(r"this is free and unencumbered software released into the public domain", re.I)),
)
NC_ND = re.compile(r"-N[CD]\b|" + _NC + r"|\bno-?derivatives?\b", re.I)

# --- SPDX ids, used when there is no text ----------------------------------------------------------
PERMISSIVE = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0", "0BSD", "Unlicense", "MIT-0",
              "Zlib", "CC-BY-4.0"}
COPYLEFT = re.compile(r"^(?:A?GPL|LGPL|MPL|EPL|CC-BY-SA)", re.I)
RESTRICTED = re.compile(r"^(?:CC-BY-NC|CC-BY-ND|PolyForm|BUSL|SSPL|Elastic|Commons-Clause)", re.I)

GITHUB_URL = re.compile(r"github\.com/([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+)", re.I)
REPO_TOKEN = re.compile(r"(?<![\w.-])([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]*[A-Za-z0-9_])")


def _result(verdict, category, spdx, reason, source):
    return {"verdict": verdict, "category": category, "spdx": spdx, "reason": reason, "source": source}


def _ai_excluded(text):
    """An exclusion word within WINDOW characters of an AI party (a bare mention of Claude is not enough)."""
    m = BLOCK_MARKERS.search(text)
    if m:
        return m.group(0)
    for ex in EXCLUSION.finditer(text):
        near = AI_PARTY.search(text, max(0, ex.start() - WINDOW), ex.end() + WINDOW)
        if near:
            return f"{ex.group(0)!r} near {near.group(0)!r}"
    return None


def licence_verdict(spdx, text=None):
    """Classify one repo's licence from its LICENSE text (when given) or else its GitHub SPDX id."""
    spdx = (spdx or "").strip()
    if text is not None:
        t = " ".join(str(text).split())  # one line: clauses wrap across lines
        hit = _ai_excluded(t)
        if hit:
            return _result("block", "ai-excluded", spdx, f"licence excludes AI use or an AI party ({hit})", "file")
        m = NON_COMMERCIAL.search(t)
        if m:
            return _result("ideas-only", "non-commercial", spdx, f"non-commercial licence ({m.group(0)})", "file")
        m = SOURCE_AVAILABLE.search(t)
        if m:
            return _result("ideas-only", "source-available", spdx, f"source-available licence ({m.group(0)})", "file")
        m = COPYLEFT_TEXT.search(t)
        if m:
            return _result("ideas-only", "copyleft", spdx, f"copyleft licence ({m.group(0)}): technique only, never code",
                           "file")
        m = PROPRIETARY.search(t) or (ALL_RIGHTS.search(t) if not GRANTED.search(t) else None)
        if m:
            return _result("ideas-only", "proprietary", spdx, f"proprietary licence ({m.group(0)})", "file")
        grants = [name for name, rx in GRANTS if rx.search(t)]
        if grants and not NC_ND.search(t):
            return _result("ok", "permissive", spdx, f"permissive grant in the licence file ({', '.join(grants)})", "file")
        return _result("review", "unknown", spdx, "licence file has no recognised grant: read it", "file")
    if spdx in PERMISSIVE:
        return _result("ok", "permissive", spdx, f"{spdx}: permissive", "spdx")
    if COPYLEFT.match(spdx):
        return _result("ideas-only", "copyleft", spdx, f"{spdx}: copyleft, technique only, never code", "spdx")
    if RESTRICTED.match(spdx):
        return _result("ideas-only", "source-available", spdx, f"{spdx}: restricted licence, technique only, never code",
                       "spdx")
    if not spdx:
        return _result("ideas-only", "no-licence", spdx, "no licence: all rights reserved", "spdx")
    if spdx.upper() == "NOASSERTION":
        return _result("review", "unknown", spdx, "NOASSERTION: GitHub could not identify the licence", "spdx")
    return _result("review", "unknown", spdx, f"{spdx}: not on the permissive or copyleft lists", "spdx")


def entry_check(entry):
    """The stored licence check of a registry entry, else the verdict from its SPDX id alone."""
    lc = entry.get("licence_check")
    if isinstance(lc, dict) and lc.get("verdict") in VERDICTS:
        return lc
    return licence_verdict(entry.get("license") or "")


def repo_refs(text, reg):
    """Registry keys named as owner/repo tokens in text, in order (case-insensitive)."""
    keys = {k.lower(): k for k in reg}
    out = []
    text = text or ""
    # URLs first: the bare-token scan only sees "github.com/owner" in https://github.com/owner/repo
    urls = [re.sub(r"(?:\.git)?[/.]*$", "", u) for u in GITHUB_URL.findall(text)]
    for tok in urls + REPO_TOKEN.findall(text):
        k = keys.get(tok.lower().rstrip("."))
        if k and k not in out:
            out.append(k)
    return out


def blocked_repo(text, reg):
    """The first owner/repo in text that is a registry key whose stored verdict is block, else None."""
    for k in repo_refs(text, reg):
        lc = reg[k].get("licence_check")
        if isinstance(lc, dict) and lc.get("verdict") == "block":
            return k
    return None
