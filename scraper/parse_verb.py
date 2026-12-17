"""Parse a verbformen.de verb page (/konjugation/<verb>.htm)."""
from __future__ import annotations

import re

from .parse_common import (
    parse_audio, parse_definition_lines, parse_english, parse_examples, parse_ipa, parse_level, parse_synonyms,
)
from .textutil import clean, norm_quotes, section_text, soupify, to_text

PERSONS = ("ich", "du", "er", "wir", "ihr", "sie")
TENSES = ("Präsens", "Präteritum", "Perfekt", "Plusquamperfekt", "Futur I", "Futur II")
SEPARABLE_PREFIXES = (
    "zurück", "zusammen", "weiter", "wieder", "vorbei", "vorher", "heraus", "herein", "herunter", "hinaus",
    "hinein", "hinunter", "fest", "fern", "frei", "statt", "teil", "kennen", "spazieren", "kaputt",
    "weg", "vor", "nach", "mit", "ab", "an", "auf", "aus", "bei", "ein", "her", "hin", "los", "zu", "um", "dar",
    "durch", "über", "unter", "wider", "da", "fort", "empor", "entgegen", "fehl", "hoch", "nieder", "voran",
    "voraus", "vorüber", "zurecht", "zwischen",
)


def _conjugation_block(block: str) -> dict[str, dict[str, str]]:
    """Parse lines like 'Präsens:\\nich habe, du hast, er hat, ...' into {tense: {person: form}}."""
    out: dict[str, dict[str, str]] = {}
    lines = block.splitlines()
    for i, ln in enumerate(lines):
        name = ln.strip().rstrip(":")
        if name in TENSES and ln.strip().endswith(":") and i + 1 < len(lines):
            forms: dict[str, str] = {}
            for part in re.split(r",\s*", lines[i + 1]):
                bits = part.strip().split(" ", 1)
                if len(bits) == 2 and bits[0] in PERSONS:
                    forms[bits[0]] = bits[1].strip()
            if forms and name not in out:
                out[name] = forms
    return out


def _canonical_pattern(tokens: list[str]) -> list[str]:
    """Put the usage pattern in a fixed order: reflexive, then cases, then prepositions A–Z.

    verbformen lists the same pattern in a different order from one visit to the next
    ("Akk., Dat., auf+A" / "Dat., Akk., auf+A"). Without a fixed order every re-check saw a "change".
    """
    def rank(t: str) -> tuple:
        if t.startswith("sich"):
            return (0, t)
        if t in ("Akk.", "Dat.", "Gen."):
            return (1, t)
        return (2, t)
    return sorted(dict.fromkeys(t for t in tokens if t), key=rank)


def normalize_pattern_fields(rec: dict) -> bool:
    """Put an already-saved verb record's pattern fields in canonical order. Returns True if anything changed."""
    raw = rec.get("usage_pattern_raw")
    if not raw:
        return False
    tokens = _canonical_pattern([t.strip() for t in raw.split(",")])
    new_raw = ", ".join(tokens)
    preps = [t for t in tokens if re.fullmatch(r"[a-zäöüß]+\+[ADG]", t) and not t.startswith("sich")]
    changed = new_raw != raw or preps != rec.get("prepositions")
    rec["usage_pattern_raw"], rec["prepositions"] = new_raw, preps
    return changed


def parse_verb(html: str, url: str) -> dict:
    soup = soupify(html)
    text = norm_quotes(to_text(soup))
    flat = re.sub(r"\s+", " ", text)

    infinitive = None
    h1 = soup.find("h1")
    if h1:
        m = re.search(r"Verbs\s+(.+)$", clean(h1.get_text("")))
        if m:
            infinitive = m.group(1)

    present_3sg = preteritum = perfect = None
    m = re.search(r'Stammformen von "([^"]+)" sind "([^"]+)", "([^"]+)" und "([^"]+)"', flat)
    if m:
        infinitive = infinitive or m.group(1)
        present_3sg, preteritum, perfect = m.group(2), m.group(3), m.group(4)

    aux_raw = None
    m = re.search(r"Als Hilfsverb von .+? wird (.+?) verwendet", flat)
    if m:
        aux_raw = clean(m.group(1).replace('"', ""))
    auxiliaries = [a for a in ("haben", "sein") if aux_raw and re.search(rf"\b{a}\b", aux_raw)]
    if not auxiliaries and perfect:
        first = perfect.split(" ", 1)[0]
        auxiliaries = ["sein"] if first in {"ist", "sind"} else ["haben"] if first in {"hat", "haben"} else []

    partizip2 = perfect.split(" ", 1)[1] if perfect and " " in perfect else None

    m = re.search(r"erfolgt\s+(unregelmäßig|regelmäßig|gemischt)", flat)
    conj_class = m.group(1) if m else None
    if not conj_class:
        m = re.search(r"^[ABC][12]\s*·\s*(unregelmäßig|regelmäßig|gemischt)", text, re.M)
        conj_class = m.group(1) if m else None

    separable_prefix = None
    if present_3sg and " " in present_3sg and infinitive:
        tail = present_3sg.rsplit(" ", 1)[1]
        base = infinitive.removeprefix("sich ").strip()
        if base.startswith(tail) and tail in SEPARABLE_PREFIXES:
            separable_prefix = tail

    # Usage pattern line, e.g. "(sich+A, Akk., zu+D, vor+D, ...)"
    pattern_raw = None
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("(") and s.endswith(")") and re.search(r"\+[ADG]\b|Akk\.|Dat\.|Gen\.|\bsich\b", s):
            pattern_raw = s[1:-1]
            break
    pattern_tokens = _canonical_pattern([t.strip() for t in pattern_raw.split(",")]) if pattern_raw else []
    if pattern_raw:
        pattern_raw = ", ".join(pattern_tokens)
    objects = sorted({{"Akk.": "Akk", "Dat.": "Dat", "Gen.": "Gen"}[t] for t in pattern_tokens if t in {"Akk.", "Dat.", "Gen."}})
    prepositions = [t for t in pattern_tokens if re.fullmatch(r"[a-zäöüß]+\+[ADG]", t) and not t.startswith("sich")]
    reflexive_use = any(t.startswith("sich") for t in pattern_tokens) or (infinitive or "").startswith("sich ")

    indicative = _conjugation_block(section_text(text, "Indikativ sind:", ("Wie ist der Konjunktiv", "Konjunktiv von")))
    if not indicative:
        indicative = _conjugation_block(text)

    imperative = []
    # "Der Imperativ von …" is the FAQ answer; plain "Imperativ von" also matches a link near the top.
    imp = section_text(text, "Der Imperativ von", ("Welche infiniten", "\n###"))
    m = re.search(r"Präsens:\s*\n(.+)", imp)
    if m:
        imperative = [x.strip() for x in m.group(1).split(",") if x.strip()]
        if any(x.split(" ", 1)[0] in ("ich", "du", "er", "sie", "es") for x in imperative):
            imperative = []   # that's a present-tense line, not the imperative

    return {
        "type": "verb",
        "infinitive": infinitive,
        "level": parse_level(text),
        "conjugation_class": conj_class,
        "auxiliaries": auxiliaries,
        "auxiliary_raw": aux_raw,
        "present_3sg": present_3sg,
        "praeteritum_3sg": preteritum,
        "perfekt_3sg": perfect,
        "partizip2": partizip2,
        "separable_prefix": separable_prefix,
        "separable": separable_prefix is not None,
        "reflexive_use": reflexive_use,
        "objects": objects,
        "prepositions": prepositions,
        "usage_pattern_raw": pattern_raw,
        "indicative": indicative,
        "imperative": imperative,
        "english": parse_english(soup),
        "definitions_de": parse_definition_lines(soup),
        "synonyms": parse_synonyms(soup, infinitive or "", "verb"),
        "ipa": parse_ipa(text),
        "examples": parse_examples(soup),
        "audio": parse_audio(soup),
        "source_url": url,
    }


# "level" is not required: many rare words have no level on the site and are simply excluded.
REQUIRED_VERB_FIELDS = ("infinitive", "partizip2", "auxiliaries", "english")
