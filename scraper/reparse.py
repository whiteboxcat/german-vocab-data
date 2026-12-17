"""Apply parser fixes to words already saved, without waiting for their next weekly/monthly check.

Runs at the start of every sync and does nothing unless PARSER_VERSION (scraper/parse_common.py)
is newer than the version the data was last parsed with:
  * words whose page is in archive/ are parsed again straight from that copy (no download)
  * other words (C1/C2 keep no page copy) that look affected are queued to download again
"""
from __future__ import annotations

import gzip
import sys

from .config import ARCHIVE_DIR, load_config
from .manual import HOLD_FOR_REVIEW, apply_manual_english
from .parse_common import PARSER_VERSION, looks_like_sentence
from .parse_noun import REQUIRED_NOUN_FIELDS, parse_noun
from .parse_verb import REQUIRED_VERB_FIELDS, normalize_pattern_fields, parse_verb
from .store import Store, archive_html, content_hash, now_iso

PARSERS = {"noun": parse_noun, "verb": parse_verb}
REQUIRED = {"noun": REQUIRED_NOUN_FIELDS, "verb": REQUIRED_VERB_FIELDS}


def looks_broken(rec: dict) -> bool:
    """Signs of old parser bugs: a German example cut short (v2), or an example sentence saved as the meaning (v5)."""
    return (any(not e["de"] or e["de"][-1] not in '.!?…"' or len(e["de"].split()) < 2
                for e in rec.get("examples", []))
            or any(looks_like_sentence(x) or len(x) > 70 for x in rec.get("english", [])))


def main() -> int:
    cfg = load_config()
    store = Store()
    have = int(store.meta.get("parser_version", 1))
    if have >= PARSER_VERSION:
        print(f"Parser version {PARSER_VERSION}: saved words are up to date.")
        return 0

    reparsed = unchanged = requeued = removed = normalized = recovered = 0
    for kind, records in store.records.items():
        for slug, old in list(records.items()):
            page = ARCHIVE_DIR / f"{kind}s" / f"{slug}.html.gz"
            key = f"{kind}:{slug}"
            if page.exists():
                html = gzip.open(page).read().decode("utf-8")
                rec = apply_manual_english({**PARSERS[kind](html, old.get("source_url", ""))}, key)
                if [f for f in REQUIRED[kind] if not rec.get(f)] == ["english"] and key in store.registry:
                    # the page has no translation at all (an earlier parser had saved an example sentence)
                    del records[slug]
                    store.registry[key].update(status="excluded", excluded_reason="no English translation on the source")
                    store.changes.append({"key": key, "change": "removed_bad_meaning"})
                    removed += 1
                    continue
                rec = {"id": slug, **rec, "rank": old.get("rank"), "zipf": old.get("zipf")}
                h = content_hash(rec)
                if h == old.get("hash"):
                    unchanged += 1
                    continue
                rec.update(first_seen=old.get("first_seen"), updated_at=now_iso(), hash=h)
                records[slug] = rec
                if key in store.registry:
                    store.registry[key]["hash"] = h
                store.changes.append({"key": key, "change": "reparsed"})
                reparsed += 1
            elif key in store.registry:
                if kind == "verb" and normalize_pattern_fields(old):
                    # same words, fixed order: stops the weekly re-check from seeing a "change" every time
                    old["hash"] = content_hash(old)
                    old["updated_at"] = now_iso()
                    store.registry[key]["hash"] = old["hash"]
                    store.changes.append({"key": key, "change": "normalized"})
                    normalized += 1
                if looks_broken(old):
                    reg = store.registry[key]
                    reg.pop("fetched_at", None)   # due again on the next sync, ahead of everything else
                    reg.pop("hash", None)
                    requeued += 1

    # Words that failed to parse earlier: their pages were saved in archive/_parse_errors/.
    targets, archive_levels = set(cfg["target_levels"]), set(cfg.get("archive_levels", cfg["target_levels"]))
    for key, reg in list(store.registry.items()):
        if reg.get("status") != "pending" or not reg.get("parse_error"):
            continue
        kind, slug = reg["kind"], reg["slug"]
        page = ARCHIVE_DIR / "_parse_errors" / f"{slug}.html.gz"
        if not page.exists():
            continue
        html = gzip.open(page).read().decode("utf-8")
        rec = apply_manual_english({**PARSERS[kind](html, reg["url"])}, key)
        if rec["level"] not in targets:
            continue
        missing = [f for f in REQUIRED[kind] if not rec.get(f)]
        if key in HOLD_FOR_REVIEW:
            missing = ["review"]
        if missing == ["english"]:
            reg.update(status="excluded", excluded_reason="no English translation on the source")
            reg.pop("parse_error", None)
        elif missing:
            reg["parse_error"] = missing          # still unreadable: leave it pending
            continue
        else:
            old = store.records[kind].get(slug) or {}
            rec = {"id": slug, **rec, "rank": old.get("rank", reg.get("rank")), "zipf": old.get("zipf")}
            rec.update(first_seen=old.get("first_seen") or reg.get("first_seen") or now_iso(),
                       updated_at=now_iso(), hash=content_hash(rec))
            store.records[kind][slug] = rec
            reg.update(status="included", hash=rec["hash"], detail_level=rec["level"])
            reg.pop("parse_error", None)
            store.changes.append({"key": key, "change": "added"})
            if rec["level"] in archive_levels:
                archive_html(kind, slug, html)
        page.unlink()
        recovered += 1

    store.meta["parser_version"] = PARSER_VERSION
    store.save_state()
    store.save_outputs(cfg["target_levels"])
    print(f"Parser version {have} → {PARSER_VERSION}: {reparsed} words fixed from saved pages, "
          f"{unchanged} unchanged, {normalized} pattern orders normalised, {removed} bad meanings removed, "
          f"{recovered} earlier parse failures resolved, {requeued} queued to download again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
