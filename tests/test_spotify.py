"""Parser tests. Page layout copied from the real New Music Friday embed page."""
import importlib.util
import json
import pathlib

import pytest

_p = pathlib.Path(__file__).parent.parent / "custom_components/rss_feed_merge/spotify.py"
spec = importlib.util.spec_from_file_location("spotify", _p)
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)


def page(tracks, title="New Music Friday", cover=True):
    entity = {"type": "playlist", "title": title, "name": title, "trackList": tracks}
    if cover:
        entity["coverArt"] = {"sources": [{"url": "https://i.scdn.co/image/abc"}]}
    data = {"props": {"pageProps": {"state": {"data": {"entity": entity}}}}}
    return (
        '<html><script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(data)
        + "</script></html>"
    )


T1 = {"uri": "spotify:track:1", "title": "Bichote", "subtitle": "Anuel AA", "duration": 200869}
T2 = {
    "uri": "spotify:track:2",
    "title": "Moves (with Jhené Aiko)",
    "subtitle": "6LACK, Jhené Aiko",
    "duration": 192000,
}


def test_parses_tracks_and_playlist():
    r = sp.parse_playlist(page([T1, T2]))
    assert r["name"] == "New Music Friday"
    assert r["image"] == "https://i.scdn.co/image/abc"
    assert r["entries"][0] == {
        "title": "Bichote",
        "summary": "Anuel AA",
        "uri": "spotify:track:1",
        "duration": "3:20",
    }
    # non-breaking space turned into a normal one
    assert r["entries"][1]["summary"] == "6LACK, Jhené Aiko"
    assert r["entries"][1]["duration"] == "3:12"


def test_limit():
    r = sp.parse_playlist(page([T1, T2, T1]), limit=2)
    assert len(r["entries"]) == 2


def test_skips_bad_tracks():
    r = sp.parse_playlist(page([T1, {"uri": "x"}, "junk", None, {"title": ""}]))
    assert len(r["entries"]) == 1


def test_missing_optional_fields():
    r = sp.parse_playlist(page([{"title": "Only Title"}], cover=False))
    assert r["image"] == ""
    assert r["entries"][0] == {"title": "Only Title", "summary": "", "uri": "", "duration": ""}


@pytest.mark.parametrize(
    "html",
    ["", "<html></html>", '<script id="__NEXT_DATA__">not json</script>',
     '<script id="__NEXT_DATA__">{"props":{}}</script>',
     page("nope")],
)
def test_bad_pages_raise(html):
    with pytest.raises(sp.SpotifyParseError):
        sp.parse_playlist(html)


@pytest.mark.parametrize(
    "text,want",
    [
        ("37i9dQZF1DX4JAvHpjipBk", "37i9dQZF1DX4JAvHpjipBk"),
        ("https://open.spotify.com/playlist/37i9dQZF1DX4JAvHpjipBk?si=abc123", "37i9dQZF1DX4JAvHpjipBk"),
        ("spotify:playlist:37i9dQZF1DX4JAvHpjipBk", "37i9dQZF1DX4JAvHpjipBk"),
        ("  ", None),
        ("", None),
        ("nope", None),
    ],
)
def test_playlist_id(text, want):
    assert sp.extract_playlist_id(text) == want
