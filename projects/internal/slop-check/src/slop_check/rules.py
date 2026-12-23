# Provenance: this rule list is original. It was written for slop-check from scratch on 2026-12-23.
# The idea of flagging AI-writing cliches came from context-dot-dev/slopsans, which has no licence,
# so none of its code, word list or scoring is used here (idea-only inspiration). No entries were
# copied from slopsans, unsloppify, defluff, slop-guard, Vale ai-tells or Wikipedia; only the broad
# category themes follow Wikipedia's "Signs of AI writing" guide.
"""The built-in rule list: one `Rule` per cliche, grouped into seven categories.

Pattern syntax (see `compile_rule`):
- matching is case-insensitive;
- a literal space matches any run of whitespace, so phrases wrapped across lines still match;
- a straight apostrophe `'` also matches the typographic one (U+2019);
- with `whole_word=True` (the default) the pattern is wrapped in `\\b...\\b`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

CATEGORIES = (
    "inflated-vocabulary",
    "puffery",
    "signposting",
    "chat-leftover",
    "hedging",
    "empty-closer",
    "structure",
)


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    pattern: str
    suggestion: str
    default_on: bool = True
    whole_word: bool = True


@cache
def _compile(pattern: str, whole_word: bool) -> re.Pattern[str]:
    p = pattern.replace("'", "['\u2019]").replace(" ", r"\s+")
    if whole_word:
        p = rf"\b(?:{p})\b"
    return re.compile(p, re.IGNORECASE)


def compile_rule(rule: Rule) -> re.Pattern[str]:
    """Return the compiled, cached regex for `rule`."""
    return _compile(rule.pattern, rule.whole_word)


_IV = "inflated-vocabulary"
_PU = "puffery"
_SP = "signposting"
_CL = "chat-leftover"
_HE = "hedging"
_EC = "empty-closer"
_ST = "structure"

# "It's not X, it's Y" / "It isn't X, it's Y" / "not just X, but Y", within one sentence.
_SUBJ = r"(?:it|this|that)(?:'s| is| was)"
_NOT_X_BUT_Y = (
    rf"\b(?:{_SUBJ} not|(?:it|this|that) (?:isn't|wasn't)) [^.!?;]{{1,60}}?[,;\u2014-]\s*{_SUBJ}\b"
    r"|\bnot (?:just|only|merely|simply) [^.!?;]{1,60}?,? but\b"
)

RULES: tuple[Rule, ...] = (
    # --- inflated-vocabulary -------------------------------------------------------------
    Rule("delve", _IV, r"delv(?:e|es|ed|ing)", "explore, look at, or just start"),
    Rule("rich-tapestry", _IV, r"rich tapestr(?:y|ies)", "name the actual mix of things"),
    Rule("leverage", _IV, r"leverag(?:e|es|ed|ing)", "use"),
    Rule("utilize", _IV, r"utili[sz](?:e|es|ed|ing|ation)", "use"),
    Rule("seamless", _IV, r"seamless(?:ly)?", "say what works and how"),
    Rule("myriad", _IV, r"myriad", "many, or give the number"),
    Rule("plethora", _IV, r"plethora", "many, or give the number"),
    Rule("multifaceted", _IV, r"multi-?faceted", "name the facets"),
    Rule("intricate", _IV, r"intricac(?:y|ies)|intricate(?:ly)?", "detailed, or describe the detail"),
    Rule("realm", _IV, r"realms?", "field, area"),
    Rule("landscape", _IV, r"(?:ever-evolving|evolving|changing|digital|modern|current) landscape|landscape of", "market, field, or be specific"),
    Rule("testament-to", _IV, r"testament to", "shows, proves"),
    Rule("embark", _IV, r"embark(?:s|ed|ing)? (?:on|upon)", "start, begin"),
    Rule("underscore", _IV, r"underscor(?:e|es|ed|ing)", "shows, stresses"),
    Rule("harness-the-power", _IV, r"harness(?:es|ed|ing)? the (?:power|potential)", "use"),
    Rule("unlock-potential", _IV, r"unlock(?:s|ed|ing)? (?:the|its|their|your) (?:full )?(?:power|potential)", "say what becomes possible"),
    Rule("pivotal", _IV, r"pivotal", "key, or explain why it matters"),
    Rule("paramount", _IV, r"paramount", "most important"),
    Rule("meticulous", _IV, r"meticulous(?:ly)?", "careful, thorough"),
    Rule("navigate-complexities", _IV, r"navigat(?:e|es|ed|ing) (?:the )?(?:complexities|intricacies|challenges|nuances)", "deal with, or name the problem"),
    Rule("holistic", _IV, r"holistic(?:ally)?", "complete, whole, or be specific"),
    Rule("synergy", _IV, r"synerg(?:y|ies|istic)", "say how the parts help each other"),
    Rule("cutting-edge", _IV, r"cutting(?:-| )edge", "new, latest, or name the feature"),
    Rule("game-changer", _IV, r"game-?chang(?:er|ers|ing)", "say what changed"),
    Rule("showcase", _IV, r"showcas(?:e|es|ed|ing)", "show"),
    Rule("beacon-of", _IV, r"beacons? of", "example of"),
    Rule("treasure-trove", _IV, r"treasure troves?", "collection, source"),
    # --- puffery -------------------------------------------------------------------------
    Rule("nestled", _PU, r"nestled", "is in, sits in"),
    Rule("boasts", _PU, r"boast(?:s|ing)", "has"),
    Rule("breathtaking", _PU, r"breathtaking(?:ly)?", "describe what you see"),
    Rule("unparalleled", _PU, r"unparall?ell?ed", "give a comparison"),
    Rule("world-class", _PU, r"world(?:-| )class", "cite the evidence"),
    Rule("state-of-the-art", _PU, r"state(?:-| )of(?:-| )the(?:-| )art", "name the technique and its date"),
    Rule("groundbreaking", _PU, r"ground-?breaking", "new, first, or cite why"),
    Rule("revolutionize", _PU, r"revolutioni[sz](?:e|es|ed|ing)", "change, and say how"),
    Rule("transformative", _PU, r"transformative", "say what changes"),
    Rule("rich-heritage", _PU, r"rich (?:cultural )?(?:history|heritage)", "give a fact from that history"),
    Rule("indelible-mark", _PU, r"indelible marks?", "say what lasted"),
    Rule("unwavering", _PU, r"unwavering(?:ly)?", "steady, constant"),
    Rule("in-the-heart-of", _PU, r"in the heart of", "in, in the centre of"),
    Rule("best-in-class", _PU, r"best(?:-| )in(?:-| )class", "cite the benchmark"),
    Rule("next-level", _PU, r"to the next level", "say what improves"),
    Rule("truly-remarkable", _PU, r"truly (?:remarkable|exceptional|unique|transformative|special)", "drop the intensifier; show why"),
    Rule("plays-vital-role", _PU, r"(?:plays?|played|playing) an? (?:vital|pivotal|crucial|key|significant|integral) role", "say what it does"),
    # --- signposting ---------------------------------------------------------------------
    Rule("lets-dive-in", _SP, r"let's (?:dive|jump|delve) (?:right )?in(?:to)?", "start with the first point"),
    Rule("in-todays-world", _SP, r"in today's (?:fast-paced |digital |modern |ever-changing )?(?:world|age|era|landscape|society)", "cut, or give a date"),
    Rule("when-it-comes-to", _SP, r"when it comes to", "for, with, about"),
    Rule("worth-noting", _SP, r"(?:it's|it is) (?:worth (?:noting|mentioning)|important to (?:note|remember))", "just say it"),
    Rule("in-this-article", _SP, r"in this (?:article|post|guide|section|blog post),? we(?:'ll| will)", "start with the content"),
    Rule("lets-explore", _SP, r"let's (?:explore|take a (?:closer|deeper) look)", "start with the content"),
    Rule("buckle-up", _SP, r"buckle up", "cut"),
    Rule("without-further-ado", _SP, r"without further ado", "cut"),
    Rule("first-and-foremost", _SP, r"first and foremost", "first"),
    Rule("at-its-core", _SP, r"at (?:its|their) core", "basically, or cut"),
    Rule("world-of", _SP, r"(?:dive|step|venture|journey|welcome) (?:in)?to the (?:fascinating |exciting |wonderful )?world of", "name the subject directly"),
    Rule("deep-dive", _SP, r"deep(?:-| )dives?", "detailed look"),
    Rule("heres-the-thing", _SP, r"here's the thing", "cut"),
    Rule("imagine-a-world", _SP, r"imagine a world (?:where|in which)", "describe the actual situation"),
    Rule("whether-youre", _SP, r"whether you're an? (?:beginner|seasoned|experienced|novice|newcomer)", "name the reader once"),
    # --- chat-leftover -------------------------------------------------------------------
    Rule("hope-this-helps", _CL, r"i hope (?:this|that) helps", "delete chat residue"),
    Rule("great-question", _CL, r"(?:great|excellent|good|fantastic) question", "delete chat residue"),
    Rule("certainly-opener", _CL, r"(?<!\w)(?:certainly|absolutely|of course)!", "delete chat residue", whole_word=False),
    Rule("as-an-ai", _CL, r"as an ai(?: language model| assistant)?", "delete chat residue"),
    Rule("feel-free", _CL, r"feel free to (?:reach out|ask|let me know)", "say how to get help"),
    Rule("let-me-know", _CL, r"let me know if you (?:have any (?:other |further |more )?questions|need (?:anything|any) (?:else|further|more))", "delete chat residue"),
    Rule("happy-to-help", _CL, r"(?:i'm|i am|i'd be|i would be) (?:happy|glad) to help", "delete chat residue"),
    Rule("heres-a-breakdown", _CL, r"here's an? (?:breakdown|rundown|quick overview)", "use a heading instead"),
    Rule("knowledge-cutoff", _CL, r"as of my (?:last )?(?:knowledge cutoff|training(?: data)?|last update)", "give a real date"),
    Rule("apologize-confusion", _CL, r"i apologi[sz]e for (?:the|any) confusion", "delete chat residue"),
    Rule("absolutely-right", _CL, r"you're (?:absolutely|completely|totally) right", "delete chat residue"),
    Rule("finds-you-well", _CL, r"i hope this (?:email|message|note) finds you well", "get to the point"),
    Rule("sure-heres", _CL, r"sure[,!] here's", "delete chat residue"),
    # --- hedging -------------------------------------------------------------------------
    Rule("arguably", _HE, r"arguably", "make the argument, or cut"),
    Rule("generally-speaking", _HE, r"generally speaking", "usually, or cut"),
    Rule("to-some-extent", _HE, r"to (?:some|a certain) extent", "say how far"),
    Rule("could-be-argued", _HE, r"it (?:could|can) be argued", "say who argues it"),
    Rule("may-potentially", _HE, r"(?:may|might|could) potentially", "may"),
    Rule("in-many-ways", _HE, r"in many ways", "name one way"),
    Rule("relatively-speaking", _HE, r"relatively speaking", "give the comparison"),
    Rule("seems-to-suggest", _HE, r"(?:seems|appears) to suggest", "suggests"),
    Rule("one-might-argue", _HE, r"one (?:might|could|may) (?:argue|say|suggest)", "say who says it"),
    # --- empty-closer --------------------------------------------------------------------
    Rule("in-conclusion", _EC, r"in conclusion", "end on the last real point"),
    Rule("in-summary", _EC, r"in summary|to sum (?:it )?up|to summari[sz]e", "end on the last real point"),
    Rule("all-in-all", _EC, r"all in all", "cut"),
    Rule("journey-ahead", _EC, r"journey (?:ahead|of (?:discovery|growth|learning))", "say what comes next"),
    Rule("key-takeaways", _EC, r"key takeaways?", "summary, or cut"),
    Rule("by-following", _EC, r"by following (?:these|this|the above) (?:steps|tips|guidelines|best practices)", "cut"),
    Rule("future-is-bright", _EC, r"the future (?:looks|is) bright", "say what is planned"),
    Rule("endless-possibilities", _EC, r"(?:endless|limitless|infinite) possibilities", "name two possibilities"),
    Rule("stay-tuned", _EC, r"stay tuned", "say when the next part lands"),
    # --- structure -----------------------------------------------------------------------
    Rule("not-x-but-y", _ST, _NOT_X_BUT_Y, "state the positive claim directly", whole_word=False),
    Rule("question-reveal", _ST, r"\bthe (?:result|answer|catch|kicker|secret|twist)\?", "state it plainly", whole_word=False),
    Rule("more-than-just", _ST, r"more than just an?", "say what it is"),
    Rule("let-that-sink-in", _ST, r"let that sink in", "cut"),
    Rule("em-dash", _ST, "\u2014", "use a comma, colon or full stop", default_on=False, whole_word=False),
    Rule("rule-of-three", _ST, r"[a-z]+, [a-z]+,? and [a-z]+", "keep the items you need", default_on=False),
)


def active_rules(strict: bool = False) -> list[Rule]:
    """Rules that run by default, plus the opt-in ones when `strict` is set."""
    return [r for r in RULES if r.default_on or strict]
