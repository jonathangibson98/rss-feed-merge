"""Turn raw feed entries into clean, readable ones.

Feed summaries are usually HTML. This strips it down to plain text, understands
muspy's "new release" emails well enough to pull out the artist, release, type
and date, and builds a plain-English `summary` that reads aloud nicely.
Everything here is plain Python so it can be tested without Home Assistant.
"""
from __future__ import annotations

from datetime import date
from html import unescape
import re
from typing import Any

MAX_TEXT = 300          # longest cleaned summary for ordinary feeds
SPOKEN_PER_SOURCE = 8   # entries per source in the read-aloud `summary`

_TAG = re.compile(r"<[^>]+>")
_BREAKS = re.compile(r"</?(?:p|br|li|ul|ol|div|h[1-6])\b[^>]*>", re.I)
_SPACE = re.compile(r"\s+")
_MUSPY = re.compile(r"a new release is available", re.I)
_MUSPY_ARTIST = re.compile(r"<a [^>]*>(.*?)</a>\s*-\s*a new release is available", re.I | re.S)
_MUSPY_LI = re.compile(r"<li>(.*?)</li>", re.I | re.S)
_RELEASE = re.compile(r"^(\d{4}(?:-\d{2}(?:-\d{2})?)?):\s*(.+)\s+\(([^()]+)\)$", re.S)
_DATE = re.compile(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$")


def clean_text(value: Any, limit: int = MAX_TEXT) -> str:
    """HTML in, one tidy line of plain text out."""
    text = str(value or "")
    text = _BREAKS.sub(" ", text)
    text = unescape(_TAG.sub("", text)).replace(" ", " ")
    text = _SPACE.sub(" ", text).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def _parse_date(text: str, today: date | None = None) -> tuple[date | None, str]:
    """(exact date or None, how to say it). Handles 2026-11-23, 2026-11, 2027."""
    m = _DATE.match(text or "")
    if not m:
        return None, text or ""
    year, month, day = m.group(1), m.group(2), m.group(3)
    try:
        if day:
            d = date(int(year), int(month), int(day))
            say = f"{d.strftime('%b')} {d.day}"
            return d, say if today and d.year == today.year else f"{say}, {year}"
        if month:
            d = date(int(year), int(month), 1)
            return d, f"{d.strftime('%B')} {year}"
    except ValueError:
        return None, text
    return None, year


def _is_future(text: str, today: date) -> bool:
    m = _DATE.match(text or "")
    if not m:
        return False
    d, _ = _parse_date(text)
    if d:
        # A month with no day counts as upcoming until the month has started.
        return d > today if m.group(3) else d.replace(day=1) > today.replace(day=1)
    return int(m.group(1)) > today.year


def clean_entry(entry: dict, today: date) -> dict:
    """One entry as {"title", "summary"} plus extras only when we understood it."""
    title = clean_text(entry.get("title"), 200)
    raw = str(entry.get("summary") or "")
    out: dict[str, Any] = {"title": title, "summary": ""}

    if _MUSPY.search(raw):
        artist = _MUSPY_ARTIST.search(raw)
        li = _MUSPY_LI.search(raw)
        rel = _RELEASE.match(clean_text(li.group(1), 0)) if li else None
        if rel:
            when, name, kind = rel.group(1), rel.group(2).strip(), rel.group(3).strip()
            exact, pretty = _parse_date(when, today)
            upcoming = _is_future(when, today)
            out["summary"] = f"{kind}, {'coming' if upcoming else 'out'} {pretty}"
            out.update(
                artist=clean_text(artist.group(1), 120) if artist else "",
                release=name,
                kind=kind,
                when=pretty,
                date=when,
                upcoming=upcoming,
            )
            return out
    out["summary"] = clean_text(raw)
    return out


def _spoken(entry: dict) -> str:
    if entry.get("release"):
        who = f"{entry['artist']}: " if entry.get("artist") else ""
        return f"{who}{entry['release']} ({entry['kind']}, {entry['when']})"
    if entry.get("uri") and entry.get("summary"):
        return f"{entry['title']} by {entry['summary']}"
    return entry["title"]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def build(sources: list[dict], today: date) -> dict[str, Any]:
    """Cleaned sources plus `summary`, a de-duplicated `combined` list and counts.

    `sources` items look like {"name", "entity_id", "entries": [raw entries]}.
    """
    cleaned: list[dict] = []   # sources as they go on the sensor: lean
    rich: list[list[dict]] = []  # the same entries with everything we worked out
    for src in sources:
        entries = []
        for raw in src["entries"]:
            entry = clean_entry(raw, today)
            if raw.get("uri"):
                entry["uri"] = raw["uri"]
            entries.append(entry)
        rich.append(entries)
        item = {k: v for k, v in src.items() if k != "entries"}
        item["count"] = len(entries)
        item["entries"] = [
            {k: e[k] for k in ("title", "summary", "uri") if k in e} for e in entries
        ]
        cleaned.append(item)

    # One list with repeats merged (two people following the same artist, say).
    combined: dict[str, dict] = {}
    for src, entries in zip(cleaned, rich):
        for entry in entries:
            key = _norm(entry["title"]) or _norm(entry["summary"])
            if key in combined:
                if src["name"] not in combined[key]["from"]:
                    combined[key]["from"].append(src["name"])
                continue
            combined[key] = {**entry, "from": [src["name"]]}
    merged = list(combined.values())
    merged.sort(key=lambda e: e.get("date") or "", reverse=True)
    dated = [e for e in merged if e.get("date")]
    other = [e for e in merged if not e.get("date")]
    merged = dated + other

    upcoming = [e for e in merged if e.get("upcoming")]
    out_now = [e for e in merged if e.get("date") and not e.get("upcoming")]
    many = len(cleaned) > 1

    def who(e: dict) -> str:
        return f" [{', '.join(e['from'])}]" if many and e.get("release") else ""

    def listing(label: str, items: list[dict]) -> str:
        more = len(items) - SPOKEN_PER_SOURCE
        tail = f", and {more} more" if more > 0 else ""
        return f"{label}: " + "; ".join(_spoken(e) + who(e) for e in items[:SPOKEN_PER_SOURCE]) + tail + "."

    sentences = []
    if upcoming:
        # Soonest first reads better than furthest first.
        sentences.append(listing("Coming up", sorted(upcoming, key=lambda e: e["date"])))
    if out_now:
        sentences.append(listing("Out now", out_now))
    for src, entries in zip(cleaned, rich):
        plain = [e for e in entries if not e.get("date")]
        if plain:
            sentences.append(listing(src["name"], plain))
    return {
        "summary": " ".join(sentences) or "Nothing new right now.",
        "sources": cleaned,
        "combined": merged,
        "combined_count": len(merged),
        "upcoming_count": len(upcoming),
    }
