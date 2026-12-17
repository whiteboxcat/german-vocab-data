"""Parser tests on saved pages. Run: python -m pytest -q"""
from pathlib import Path

from scraper.parse_noun import parse_noun
from scraper.parse_search import parse_search
from scraper.parse_verb import parse_verb

FX = Path(__file__).parent / "fixtures"


def load(name):
    return (FX / name).read_text(encoding="utf-8")


def test_verb_haben():
    v = parse_verb(load("verb_haben.html"), "https://www.verbformen.de/konjugation/haben.htm")
    assert v["infinitive"] == "haben"
    assert v["level"] == "A1"
    assert v["conjugation_class"] == "unregelmäßig"
    assert v["auxiliaries"] == ["haben"]
    assert v["present_3sg"] == "hat"
    assert v["praeteritum_3sg"] == "hatte"
    assert v["partizip2"] == "gehabt"
    assert v["separable"] is False
    assert v["english"][:2] == ["have", "possess"]
    assert v["indicative"]["Präsens"]["du"] == "hast"
    assert v["indicative"]["Perfekt"]["er"] == "hat gehabt"
    assert v["indicative"]["Futur II"]["wir"] == "werden gehabt haben"
    assert "Konjunktiv" not in str(v["indicative"].keys())
    assert v["imperative"][0] == "habe (du)"
    assert v["ipa"][0] == "/ˈhaːbən/"
    assert v["objects"] == ["Akk"]
    assert "zu+D" in v["prepositions"]
    assert v["examples"][0] == {"de": "Ich habe eine.", "en": "I have one."}
    assert v["examples"][1]["de"] == "Alle hatten Hunger."
    assert "infinitiv" in v["audio"]
    assert v["definitions_de"][0].startswith("eine Sache besitzen")


def test_verb_anrufen_separable():
    v = parse_verb(load("verb_anrufen.html"), "https://www.verbformen.de/konjugation/anrufen.htm")
    assert v["separable"] is True and v["separable_prefix"] == "an"
    assert v["praeteritum_3sg"] == "rief an"
    assert v["partizip2"] == "angerufen"
    assert v["objects"] == ["Akk"]
    assert v["prepositions"] == ["bei+D", "wegen+G"]
    assert v["indicative"]["Präsens"]["ich"] == "rufe an"
    assert v["examples"][0]["de"] == "Ich rufe dich morgen an."


def test_noun_tisch():
    n = parse_noun(load("noun_tisch.html"), "https://www.verbformen.de/deklination/substantive/Tisch.htm")
    assert n["lemma"] == "Tisch"
    assert n["article"] == "der" and n["gender"] == "m"
    assert n["plural"] == "Tische"
    assert n["genitive"] == "Tisch(e)s"
    assert n["level"] == "A1"
    assert n["english"] == ["table", "desk"]
    assert n["ipa"] == ["/tɪʃ/", "/ˈtɪʃəs/", "/ˈtɪʃə/"]
    assert n["examples"][0] == {"de": "Er sitzt am Tisch.", "en": "He's sitting at the table."}
    assert "grundform" in n["audio"] and "plural" in n["audio"]


def test_search_listing():
    rows = {r["slug"]: r for r in parse_search(load("search_tisch.html"))}
    assert set(rows) == {"Tisch", "tischen", "Tischbein", "Tischgespra3ch"}  # adjective + nav links ignored
    assert rows["Tisch"]["listing_level"] == "A1" and rows["Tisch"]["kind"] == "noun"
    assert rows["Tisch"]["headword_norm"] == "tisch"
    assert rows["tischen"]["listing_level"] is None and rows["tischen"]["kind"] == "verb"
    assert rows["Tischbein"]["listing_level"] == "C2"


def test_search_live_page():
    """Real verbformen search page (saved Oct 2026): results are div.bTrf blocks with onclick links."""
    rows = {r["slug"]: r for r in parse_search(load("search_tisch_live.html"))}
    assert rows["Tisch"]["kind"] == "noun" and rows["Tisch"]["listing_level"] == "A1"
    assert rows["Tisch"]["headword_norm"] == "tisch"
    assert rows["tischen"]["kind"] == "verb" and rows["tischen"]["listing_level"] is None
    assert rows["Tischbein"]["listing_level"] == "C2"
    assert "tischfertig" not in rows  # adjective
    assert len(rows) >= 15


def test_search_page_without_nouns_or_verbs():
    """Real page for "auch" (Oct 2026): only adverbs/conjunctions. It's a valid page, not unreadable."""
    from scraper.parse_search import page_has_results
    html = load("search_auch_live.html")
    assert parse_search(html) == []
    assert page_has_results(html)
    assert not page_has_results("<html><body>Bitte warten …</body></html>")


def test_examples_keep_the_whole_sentence():
    """Real page (Oct 2026): the verb in examples is split into highlighted pieces (w|ä|sch|t)."""
    v = parse_verb(load("verb_waschen_live.html"), "https://www.verbformen.de/konjugation/waschen.htm")
    des = [e["de"] for e in v["examples"]]
    assert "Er wäscht sich." in des, des
    assert all(len(d.split()) >= 2 and d[-1] in ".!?" for d in des), des


def test_imperative_on_real_page():
    """The page links to "Bildung Imperativ von waschen" near the top; the real forms are further down."""
    v = parse_verb(load("verb_waschen_live.html"), "https://www.verbformen.de/konjugation/waschen.htm")
    assert v["imperative"] == ["wasche (du)", "waschen wir", "wascht (ihr)", "waschen Sie"], v["imperative"]
    assert v["indicative"]["Präsens"]["du"] == "wäschst"


# --- parser v5: pages that used to fail or give wrong meanings (real saved pages) --------------------------------
import gzip


def load_gz(name):
    return gzip.open(FX / name, "rt", encoding="utf-8").read()


def test_plural_only_noun_gets_article_die():
    n = parse_noun(load_gz("noun_Eltern.html.gz"), "https://www.verbformen.de/deklination/substantive/Eltern.htm")
    assert n["article"] == "die" and n["plural_only"] is True
    assert n["plural"] == "Eltern" and n["english"][:2] == ["parents", "Father and mother"]


def test_noun_with_very_long_meaning_list_is_cut_not_rejected():
    n = parse_noun(load_gz("noun_Anlage.html.gz"), "u")
    assert n["article"] == "die" and n["english"][0] == "attachment"
    assert 3 <= len(n["english"]) < 60 and len(", ".join(n["english"])) <= 400


def test_verb_with_very_long_meaning_list_is_cut_not_rejected():
    v = parse_verb(load_gz("verb_abnehmen.html.gz"), "u")
    assert v["english"][:3] == ["take off", "decrease", "lose weight"] and len(", ".join(v["english"])) <= 400


def test_example_sentence_is_never_used_as_the_meaning():
    n = parse_noun(load_gz("noun_Poster.html.gz"), "u")
    assert n["english"] == ["poster"]
    d = parse_noun(load_gz("noun_Deutsche.html.gz"), "u")      # page has no translation at all
    assert d["english"] == []


def test_manual_english_only_fills_gaps():
    from scraper.manual import apply_manual_english
    rec = apply_manual_english({"english": []}, "noun:Deutsche")
    assert rec["english"][0] == "German (language)" and rec["english_source"] == "manual"
    keep = apply_manual_english({"english": ["from the site"]}, "noun:Deutsche")
    assert keep["english"] == ["from the site"] and "english_source" not in keep


def test_usage_pattern_order_is_stable():
    from scraper.parse_verb import _canonical_pattern, normalize_pattern_fields
    a = _canonical_pattern(["sich+D", "sich+A", "Akk.", "Dat.", "auf+A", "in+A"])
    b = _canonical_pattern(["Dat.", "in+A", "Akk.", "auf+A", "sich+A", "sich+D"])
    assert a == b == ["sich+A", "sich+D", "Akk.", "Dat.", "auf+A", "in+A"]
    rec = {"usage_pattern_raw": "Akk., mit+D, an+A, an+D", "prepositions": ["mit+D", "an+A", "an+D"]}
    assert normalize_pattern_fields(rec) is True
    assert rec["usage_pattern_raw"] == "Akk., an+A, an+D, mit+D" and rec["prepositions"] == ["an+A", "an+D", "mit+D"]
    assert normalize_pattern_fields(rec) is False


def test_homograph_pages_can_be_held_back():
    from scraper.manual import HOLD_FOR_REVIEW
    assert "noun:Stift" in HOLD_FOR_REVIEW
