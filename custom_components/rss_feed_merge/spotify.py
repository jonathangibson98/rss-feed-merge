"""Read a public Spotify playlist (like New Music Friday) without the Web API.

Spotify closed its Web API to editorial playlists for newer apps, so this reads
the public embed page instead. It needs no login, no developer app and no keys.
The page carries the track list as JSON; this file only parses it.
"""
from __future__ import annotations

import json
import re
from typing import Any

EMBED_URL = "https://open.spotify.com/embed/playlist/{playlist_id}"

_NEXT_DATA = re.compile(
    r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S | re.I
)
_PLAYLIST_ID = re.compile(r"(?:playlist[/:])?([A-Za-z0-9]{22})")


class SpotifyParseError(ValueError):
    """The page did not look like a playlist."""


def extract_playlist_id(text: str) -> str | None:
    """Accept a playlist link, a spotify: URI, or a bare 22-character id."""
    text = (text or "").strip()
    if not text:
        return None
    match = _PLAYLIST_ID.search(text.split("?")[0])
    return match.group(1) if match else None


def _clean(value: Any) -> str:
    # Spotify separates artists with a non-breaking space after the comma.
    return " ".join(str(value or "").replace(" ", " ").split())


def _format_duration(ms: Any) -> str:
    try:
        seconds = int(ms) // 1000
    except (TypeError, ValueError):
        return ""
    return f"{seconds // 60}:{seconds % 60:02d}"


def parse_playlist(html: str, limit: int = 50) -> dict[str, Any]:
    """Return {"name", "image", "entries"} from an embed page.

    Each entry has title, summary (the artists), uri and duration. Raises
    SpotifyParseError if the page has no recognisable track list.
    """
    match = _NEXT_DATA.search(html or "")
    if not match:
        raise SpotifyParseError("no embedded data on the page")
    try:
        data = json.loads(match.group(1))
        entity = data["props"]["pageProps"]["state"]["data"]["entity"]
        tracks = entity["trackList"]
    except (ValueError, KeyError, TypeError) as err:
        raise SpotifyParseError(f"unexpected page layout: {err}") from err
    if not isinstance(tracks, list):
        raise SpotifyParseError("track list is not a list")

    entries: list[dict[str, str]] = []
    for track in tracks:
        if not isinstance(track, dict) or not track.get("title"):
            continue
        entries.append(
            {
                "title": _clean(track.get("title")),
                "summary": _clean(track.get("subtitle")),
                "uri": str(track.get("uri") or ""),
                "duration": _format_duration(track.get("duration")),
            }
        )
        if limit and len(entries) >= limit:
            break

    image = ""
    sources = (entity.get("coverArt") or {}).get("sources") or []
    if sources and isinstance(sources[0], dict):
        image = str(sources[0].get("url") or "")

    return {
        "name": _clean(entity.get("title") or entity.get("name")),
        "image": image,
        "entries": entries,
    }
