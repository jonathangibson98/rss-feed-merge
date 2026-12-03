"""Cleaner tests, using muspy entries copied from a real sensor."""
import importlib.util
import pathlib
from datetime import date

_p = pathlib.Path(__file__).parent.parent / "custom_components/rss_feed_merge/friendly.py"
spec = importlib.util.spec_from_file_location("friendly", _p)
fr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fr)

TODAY = date(2026, 12, 3)

AMAZON = (
    '<p><strong>Amazon:</strong> <a href="http://www.amazon.ca/gp/search?ie=UTF8&amp;keywords=X&amp;tag=muspy08-20">Canada</a> |\n'
    '<a href="http://www.amazon.de/gp/search?ie=UTF8&amp;keywords=X">Deutschland</a></p>\n'
    '<p>Visit <a href="https://muspy.com/">muspy</a> for more information.</p>'
)


def muspy(artist, line):
    return (
        f'<p><a href="https://muspy.com/artist/abc">{artist}</a> - a new release is available:</p>\n'
        f"<ul><li>{line}</li></ul>\n" + AMAZON
    )


def entry(artist, release, line):
    return {"title": f"{artist} - {release}", "summary": muspy(artist, line)}


def test_muspy_entry_becomes_clean():
    e = fr.clean_entry(entry("Kodak Black", "Tèt kale bobis", "2026-11-23: Tèt kale bobis (Single)"), TODAY)
    assert e == {
        "title": "Kodak Black - Tèt kale bobis",
        "summary": "Single, out Nov 23",
        "artist": "Kodak Black",
        "release": "Tèt kale bobis",
        "kind": "Single",
        "when": "Nov 23",
        "date": "2026-11-23",
        "upcoming": False,
    }
    assert "amazon" not in str(e).lower() and "<" not in str(e)


def test_upcoming_and_year_only():
    soon = fr.clean_entry(entry("Starset", "r e v e l a t 1 0 n s", "2026-12-04: r e v e l a t 1 0 n s (Album)"), TODAY)
    assert soon["upcoming"] is True and soon["summary"] == "Album, coming Dec 4"
    year = fr.clean_entry(entry("Ice Nine Kills", "Every Flick in the Book: The Silver Scream 3", "2027: Every Flick in the Book: The Silver Scream 3 (Album)"), TODAY)
    assert year["release"] == "Every Flick in the Book: The Silver Scream 3"  # colon inside the name survives
    assert year["summary"] == "Album, coming 2027" and year["upcoming"] is True
    same_year = fr.clean_entry(entry("A", "B", "2026: B (EP)"), TODAY)
    assert same_year["upcoming"] is False  # this year, date unknown: don't call it coming
    month = fr.clean_entry(entry("A", "B", "2027-02: B (EP)"), TODAY)
    assert month["summary"] == "EP, coming February 2027"
    today_ = fr.clean_entry(entry("A", "B", "2026-12-03: B (Single)"), TODAY)
    assert today_["upcoming"] is False  # released today counts as out


def test_parentheses_in_release_name():
    e = fr.clean_entry(
        entry("Beyoncé Knowles", "x", "2026-11-12: Sing a Song (Maurice Joshua remix) [instrumental] (Single)"), TODAY
    )
    assert e["release"] == "Sing a Song (Maurice Joshua remix) [instrumental]" and e["kind"] == "Single"


def test_ordinary_feed_gets_plain_text():
    e = fr.clean_entry(
        {"title": "Storm &amp; flood <b>warning</b>", "summary": "<p>Heavy&nbsp;rain.</p><p>Stay <a href='x'>safe</a>.</p>"}, TODAY
    )
    assert e == {"title": "Storm & flood warning", "summary": "Heavy rain. Stay safe."}


def test_long_text_is_trimmed_and_junk_is_safe():
    e = fr.clean_entry({"title": "t", "summary": "word " * 200}, TODAY)
    assert len(e["summary"]) == fr.MAX_TEXT and e["summary"].endswith("…")
    assert fr.clean_entry({}, TODAY) == {"title": "", "summary": ""}
    assert fr.clean_entry({"title": None, "summary": None}, TODAY) == {"title": "", "summary": ""}
    # looks like muspy but we can't read the release line: fall back to plain text
    odd = fr.clean_entry({"title": "x", "summary": "<p>a new release is available</p><ul><li>soon</li></ul>"}, TODAY)
    assert odd["summary"] == "a new release is available soon" and "release" not in odd


def sources():
    return [
        {"name": "Jon", "entity_id": "sensor.a", "entries": [
            entry("Starset", "r e v e l a t 1 0 n s", "2026-12-04: r e v e l a t 1 0 n s (Album)"),
            entry("Ice Nine Kills", "Every Flick", "2027: Every Flick (Album)"),
            entry("21 Savage", "Cookin", "2026-11-23: Cookin (Single)"),
        ]},
        {"name": "MJ", "entity_id": "sensor.b", "entries": [
            entry("21 Savage", "Cookin", "2026-11-23: Cookin (Single)"),
            entry("Latto", "50 Bands", "2026-11-23: 50 Bands (Single)"),
        ]},
        {"name": "Spotify - New Music Friday", "entity_id": "spotify:playlist:x", "image": "https://i/x",
         "entries": [{"title": "Bichote", "summary": "Anuel AA", "uri": "spotify:track:1"}]},
    ]


def test_build_summary_reads_well():
    r = fr.build(sources(), TODAY)
    assert r["summary"] == (
        "Coming up: Starset: r e v e l a t 1 0 n s (Album, Dec 4) [Jon]; Ice Nine Kills: Every Flick (Album, 2027) [Jon]. "
        "Out now: 21 Savage: Cookin (Single, Nov 23) [Jon, MJ]; Latto: 50 Bands (Single, Nov 23) [MJ]. "
        "Spotify - New Music Friday: Bichote by Anuel AA."
    ), r["summary"]
    assert r["upcoming_count"] == 2 and r["combined_count"] == 5


def test_build_merges_repeats_and_keeps_extras():
    r = fr.build(sources(), TODAY)
    cook = [e for e in r["combined"] if e.get("release") == "Cookin"]
    assert len(cook) == 1 and cook[0]["from"] == ["Jon", "MJ"]
    assert [s["count"] for s in r["sources"]] == [3, 2, 1]  # each person's own list is untouched
    sp = r["sources"][2]
    assert sp["image"] == "https://i/x" and sp["entries"][0]["uri"] == "spotify:track:1"
    assert r["combined"][-1]["title"] == "Bichote"  # undated go after dated
    assert r["sources"][0]["entries"][0] == {"title": "Starset - r e v e l a t 1 0 n s", "summary": "Album, coming Dec 4"}


def test_build_caps_long_lists_and_handles_empty():
    many = [{"name": "N", "entity_id": "e", "entries": [{"title": f"Story {i}", "summary": ""} for i in range(20)]}]
    r = fr.build(many, TODAY)
    assert r["summary"].endswith("Story 7, and 12 more.")
    assert len(r["sources"][0]["entries"]) == 20  # the sensor still holds them all
    assert fr.build([], TODAY)["summary"] == "Nothing new right now."


def test_single_source_has_no_who_tags():
    r = fr.build(sources()[:1], TODAY)
    assert "[" not in r["summary"]


def test_attribute_size_drops_a_lot():
    import json
    big = [{"name": "x", "entity_id": "e", "entries": [entry("Artist %d" % i, "Release", "2026-11-06: Release (Single)") for i in range(30)]}]
    raw = len(json.dumps(big))
    r = fr.build(big, TODAY)
    # Everything the sensor now holds (clean sources, merged list and summary) is still well under the raw HTML.
    assert len(json.dumps(r["sources"])) < raw / 3
    assert len(json.dumps(r)) < raw
