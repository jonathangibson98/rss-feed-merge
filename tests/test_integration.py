"""Run the real integration inside a real Home Assistant."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.rss_feed_merge.const import DOMAIN

from .test_spotify import T1, T2, page

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

NMF = "37i9dQZF1DX4JAvHpjipBk"


class FakeResp:
    def __init__(self, body, status=200):
        self._body, self._status = body, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def raise_for_status(self):
        if self._status >= 400:
            raise RuntimeError(f"HTTP {self._status}")

    async def text(self):
        return self._body


class FakeSession:
    def __init__(self, body="", status=200, boom=False):
        self.body, self.status, self.boom, self.urls = body, status, boom, []

    def get(self, url, **kw):
        self.urls.append(url)
        if self.boom:
            raise OSError("network down")
        return FakeResp(self.body, self.status)


def _patch(session):
    return patch(
        "custom_components.rss_feed_merge.sensor.async_get_clientsession",
        return_value=session,
    )


def _feeds(hass):
    hass.states.async_set(
        "sensor.news_a",
        "3",
        {"friendly_name": "News A", "entries": [
            {"title": "A1", "summary": "s1", "link": "x"},
            {"title": "A2", "summary": "s2"},
        ]},
    )
    hass.states.async_set(
        "sensor.music_b",
        "1",
        {"friendly_name": "Music B", "entries": [{"title": "B1", "summary": "bs"}]},
    )


async def _setup(hass, data, options=None):
    entry = MockConfigEntry(domain=DOMAIN, data=data, options=options or {}, title="t")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _sensor(hass):
    st = hass.states.get("sensor.new_music")
    assert st is not None
    return st


async def test_old_install_unchanged(hass: HomeAssistant):
    """Entries saved before Spotify existed behave exactly as before."""
    _feeds(hass)
    session = FakeSession()
    with _patch(session):
        await _setup(hass, {"name": "New Music", "feeds": ["sensor.news_a", "sensor.music_b"]})
    st = _sensor(hass)
    assert st.state == "3"
    srcs = st.attributes["sources"]
    assert [s["name"] for s in srcs] == ["News A", "Music B"]
    assert srcs[0]["entries"] == [
        {"title": "A1", "summary": "s1"},
        {"title": "A2", "summary": "s2"},
    ]
    assert session.urls == []  # never touched the network


async def test_spotify_added(hass: HomeAssistant):
    _feeds(hass)
    session = FakeSession(page([T1, T2]))
    with _patch(session):
        await _setup(hass, {
            "name": "New Music", "feeds": ["sensor.music_b"],
            "include_spotify": True, "spotify_playlist": NMF, "spotify_limit": 25,
        })
    assert session.urls == [f"https://open.spotify.com/embed/playlist/{NMF}"]
    st = _sensor(hass)
    assert st.state == "3"  # 1 rss + 2 songs
    srcs = st.attributes["sources"]
    assert [s["name"] for s in srcs] == ["Music B", "Spotify - New Music Friday"]
    sp = srcs[1]
    assert sp["entity_id"] == f"spotify:playlist:{NMF}"
    assert sp["image"] == "https://i.scdn.co/image/abc"
    assert sp["entries"][0] == {"title": "Bichote", "summary": "Anuel AA", "uri": "spotify:track:1"}


async def test_spotify_only_no_feeds(hass: HomeAssistant):
    session = FakeSession(page([T1]))
    with _patch(session):
        await _setup(hass, {"name": "New Music", "feeds": [],
                            "include_spotify": True, "spotify_playlist": NMF})
    assert _sensor(hass).state == "1"


async def test_options_override_data(hass: HomeAssistant):
    _feeds(hass)
    session = FakeSession(page([T1, T2]))
    with _patch(session):
        await _setup(
            hass,
            {"name": "New Music", "feeds": ["sensor.news_a"]},
            {"feeds": ["sensor.music_b"], "include_spotify": True,
             "spotify_playlist": NMF, "spotify_limit": 1},
        )
    st = _sensor(hass)
    assert [s["name"] for s in st.attributes["sources"]] == ["Music B", "Spotify - New Music Friday"]
    assert st.state == "2"  # limit of 1 song


async def test_failure_keeps_last_good_and_recovers(hass: HomeAssistant, caplog):
    session = FakeSession(page([T1, T2]))
    with _patch(session):
        await _setup(hass, {"name": "New Music", "feeds": [],
                            "include_spotify": True, "spotify_playlist": NMF})
        assert _sensor(hass).state == "2"

        session.boom = True
        for _ in range(2):
            async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=7))
            await hass.async_block_till_done()
            session.urls.clear()
        assert _sensor(hass).state == "2"  # last good copy kept
        warns = [r for r in caplog.records if r.levelname == "WARNING" and "Couldn't read Spotify" in r.message]
        assert len(warns) == 1  # warned once, not every refresh

        session.boom = False
        session.body = page([T1])
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=14))
        await hass.async_block_till_done()
        assert _sensor(hass).state == "1"


async def test_bad_page_and_http_error_keep_sensor_alive(hass: HomeAssistant):
    _feeds(hass)
    for body, status in (("<html>blocked</html>", 200), ("nope", 403)):
        session = FakeSession(body, status)
        with _patch(session):
            entry = await _setup(hass, {"name": "New Music", "feeds": ["sensor.music_b"],
                                        "include_spotify": True, "spotify_playlist": NMF})
        assert _sensor(hass).state == "1"  # rss still works
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()


async def test_unload(hass: HomeAssistant):
    session = FakeSession(page([T1]))
    with _patch(session):
        entry = await _setup(hass, {"name": "New Music", "feeds": [],
                                    "include_spotify": True, "spotify_playlist": NMF})
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        n = len(session.urls)
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=7))
        await hass.async_block_till_done()
    assert len(session.urls) == n  # timer was cancelled


# ---- config flow ----------------------------------------------------------

async def test_flow_defaults_and_link_cleanup(hass: HomeAssistant):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] == "form"
    keys = {str(k): k for k in r["data_schema"].schema}
    assert keys["include_spotify"].default() is False
    assert keys["spotify_playlist"].default() == NMF
    assert keys["spotify_limit"].default() == 25

    with _patch(FakeSession(page([T1]))):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {
            "name": "New Music", "feeds": [], "include_spotify": True,
            "spotify_playlist": f"https://open.spotify.com/playlist/{NMF}?si=zzz",
            "spotify_limit": 10,
        })
        await hass.async_block_till_done()
    assert r["type"] == "create_entry"
    assert r["data"]["spotify_playlist"] == NMF
    assert r["data"]["include_spotify"] is True


async def test_flow_rejects_bad_playlist_only_when_enabled(hass: HomeAssistant):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {
        "name": "X", "feeds": [], "include_spotify": True,
        "spotify_playlist": "garbage", "spotify_limit": 5})
    assert r["type"] == "form" and r["errors"] == {"spotify_playlist": "invalid_playlist"}
    # Spotify off: junk in the box is ignored and replaced by the default.
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {
        "name": "X", "feeds": [], "include_spotify": False,
        "spotify_playlist": "garbage", "spotify_limit": 5})
    assert r["type"] == "create_entry"
    assert r["data"]["spotify_playlist"] == NMF


async def test_options_flow(hass: HomeAssistant):
    _feeds(hass)
    with _patch(FakeSession(page([T1, T2]))):
        entry = await _setup(hass, {"name": "New Music", "feeds": ["sensor.news_a"]})
        assert _sensor(hass).state == "2"
        r = await hass.config_entries.options.async_init(entry.entry_id)
        assert r["type"] == "form"
        keys = {str(k): k for k in r["data_schema"].schema}
        assert keys["include_spotify"].default() is False
        assert keys["feeds"].default() == ["sensor.news_a"]
        r = await hass.config_entries.options.async_configure(r["flow_id"], {
            "feeds": ["sensor.news_a"], "include_spotify": True,
            "spotify_playlist": NMF, "spotify_limit": 25})
        assert r["type"] == "create_entry"
        await hass.async_block_till_done()
    assert _sensor(hass).state == "4"  # reloaded with 2 articles + 2 songs


# ---- friendly output -------------------------------------------------------

from datetime import datetime  # noqa: E402

from .test_friendly import entry as muspy_entry  # noqa: E402


async def test_friendly_attributes_and_midnight_rollover(hass: HomeAssistant):
    hass.states.async_set("sensor.jon", "2", {"friendly_name": "Jon", "entries": [
        muspy_entry("Starset", "Voyager", "2026-12-04: Voyager (Album)"),
        muspy_entry("21 Savage", "Cookin", "2026-11-23: Cookin (Single)"),
    ]})
    hass.states.async_set("sensor.mj", "1", {"friendly_name": "MJ", "entries": [
        muspy_entry("21 Savage", "Cookin", "2026-11-23: Cookin (Single)"),
    ]})
    tz = dt_util.get_default_time_zone()
    day3 = datetime(2026, 12, 3, 12, 0, tzinfo=tz)
    # No Spotify here: its own refresh timer would also recalculate and hide a missing midnight timer.
    with patch("custom_components.rss_feed_merge.sensor.dt_util.now", return_value=day3):
        await _setup(hass, {"name": "New Music", "feeds": ["sensor.jon", "sensor.mj"]})
        st = _sensor(hass)
        a = st.attributes
        assert st.state == "3"  # still the raw count of everything
        assert a["summary"] == (
            "Coming up: Starset: Voyager (Album, Dec 4) [Jon]. "
            "Out now: 21 Savage: Cookin (Single, Nov 23) [Jon, MJ]."
        )
        assert a["combined_count"] == 2 and a["upcoming_count"] == 1
        assert "amazon" not in str(a).lower() and "<p>" not in str(a)
        assert a["sources"][0]["entries"][0] == {"title": "Starset - Voyager", "summary": "Album, coming Dec 4"}

        # Next day at midnight nothing changed in any feed, but it should now be out.
        day4 = datetime(2026, 12, 4, 0, 0, 10, tzinfo=tz)
        with patch("custom_components.rss_feed_merge.sensor.dt_util.now", return_value=day4):
            async_fire_time_changed(hass, day4)
            await hass.async_block_till_done()
        a = _sensor(hass).attributes
        assert a["upcoming_count"] == 0
        assert a["summary"].startswith("Out now: Starset: Voyager (Album, Dec 4)")
