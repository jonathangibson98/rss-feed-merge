"""Combined news feed sensor."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_FEEDS,
    CONF_NAME,
    CONF_PLAYLIST,
    CONF_SPOTIFY,
    CONF_SPOTIFY_LIMIT,
    DEFAULT_NAME,
    DEFAULT_PLAYLIST,
    DEFAULT_SPOTIFY_LIMIT,
    SPOTIFY_REFRESH_HOURS,
)
from .friendly import build
from .spotify import EMBED_URL, parse_playlist

_LOGGER = logging.getLogger(__name__)

_HEADERS = {"User-Agent": "Mozilla/5.0 (Home Assistant RSS Feed Merge)"}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    # Options (from Configure) win over what was saved at setup.
    conf = {**entry.data, **entry.options}
    async_add_entities([AllNewsFeedsSensor(entry, conf)])


class AllNewsFeedsSensor(SensorEntity):
    """Groups the title and summary of every selected feed sensor by source."""

    _attr_icon = "mdi:newspaper-variant-multiple"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, conf: dict) -> None:
        self._feeds: list[str] = conf.get(CONF_FEEDS, [])
        self._spotify_on: bool = bool(conf.get(CONF_SPOTIFY, False))
        self._playlist: str = conf.get(CONF_PLAYLIST) or DEFAULT_PLAYLIST
        self._limit: int = int(conf.get(CONF_SPOTIFY_LIMIT, DEFAULT_SPOTIFY_LIMIT))
        self._spotify: dict | None = None
        self._spotify_warned = False
        # Old installs have no name saved, so they keep "All News Feeds".
        self._attr_name = entry.data.get(CONF_NAME, DEFAULT_NAME)
        self._attr_unique_id = f"{entry.entry_id}_all_news_feeds"
        self._attr_native_value = 0
        self._attr_extra_state_attributes = {"sources": []}

    async def async_added_to_hass(self) -> None:
        if self._feeds:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, self._feeds, self._feed_changed
                )
            )
        # "Coming up" turns into "Out now" at midnight even if no feed changed.
        self.async_on_remove(
            async_track_time_change(self.hass, self._midnight, hour=0, minute=0, second=5)
        )
        if self._spotify_on:
            self.async_on_remove(
                async_track_time_interval(
                    self.hass,
                    self._spotify_tick,
                    timedelta(hours=SPOTIFY_REFRESH_HOURS),
                )
            )
            # Don't make setup wait on the network.
            self.hass.async_create_task(self._refresh_spotify())
        self._recalculate()

    @callback
    def _feed_changed(self, event) -> None:
        self._recalculate()
        self.async_write_ha_state()

    @callback
    def _midnight(self, now) -> None:
        self._recalculate()
        self.async_write_ha_state()

    async def _spotify_tick(self, now) -> None:
        await self._refresh_spotify()

    async def _refresh_spotify(self) -> None:
        """Fetch the playlist. A failure keeps the last good copy."""
        url = EMBED_URL.format(playlist_id=self._playlist)
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(url, headers=_HEADERS, timeout=30) as resp:
                resp.raise_for_status()
                html = await resp.text()
            self._spotify = parse_playlist(html, self._limit)
            self._spotify_warned = False
        except Exception as err:  # noqa: BLE001
            # Warn once per outage, then stay quiet until it works again.
            log = _LOGGER.debug if self._spotify_warned else _LOGGER.warning
            log("Couldn't read Spotify playlist %s: %s", self._playlist, err)
            self._spotify_warned = True
            return
        self._recalculate()
        self.async_write_ha_state()

    def _recalculate(self) -> None:
        sources: list[dict] = []
        total = 0
        for feed in self._feeds:
            state = self.hass.states.get(feed)
            entries = state.attributes.get("entries") if state else None
            if not entries or not isinstance(entries, list):
                _LOGGER.debug("Skipping %s - no entries found", feed)
                continue
            slim = [
                {"title": e.get("title", ""), "summary": e.get("summary", "")}
                for e in entries
                if isinstance(e, dict)
            ]
            sources.append(
                {
                    "name": state.attributes.get("friendly_name", feed),
                    "entity_id": feed,
                    "entries": slim,
                }
            )
            total += len(slim)
        if self._spotify_on and self._spotify and self._spotify["entries"]:
            tracks = self._spotify["entries"]
            sources.append(
                {
                    "name": f"Spotify - {self._spotify['name'] or 'Playlist'}",
                    "entity_id": f"spotify:playlist:{self._playlist}",
                    "image": self._spotify["image"],
                    # title = song, summary = artists; uri works with play_media.
                    "entries": [
                        {
                            "title": t["title"],
                            "summary": t["summary"],
                            "uri": t["uri"],
                        }
                        for t in tracks
                    ],
                }
            )
            total += len(tracks)
        self._attr_native_value = total
        # Clean the text up and add a read-aloud summary and one merged list.
        self._attr_extra_state_attributes = build(sources, dt_util.now().date())
        _LOGGER.debug("Combined %s articles from %s sources", total, len(sources))
