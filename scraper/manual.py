"""Meanings we wrote ourselves, for the few words verbformen.de has no English translation for."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "seeds" / "manual_english.json"


@lru_cache(maxsize=1)
def _load() -> dict[str, list[str]]:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, list) and v}


def apply_manual_english(rec: dict, key: str) -> dict:
    """Fill in `english` from our own list when the source has none. Never overrides the source."""
    if not rec.get("english") and key in _load():
        rec["english"] = list(_load()[key])
        rec["english_source"] = "manual"
    return rec


# Pages that parse fine but would teach the wrong word. "Stift" (A1) is verbformen's page for "das Stift"
# (foundation, convent); learners need "der Stift" (pencil). Kept out of the data until someone adds the
# right entry. Remove a key from this set once it has been checked.
HOLD_FOR_REVIEW = {"noun:Stift"}
