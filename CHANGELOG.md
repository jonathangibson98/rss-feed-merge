# Changelog

## 3.3.0
- **Readable sensor.** Feed text is now cleaned up: HTML tags, link lists and entities are stripped, and long summaries are trimmed. muspy "new release" entries are understood and read as `Single, out Nov 23` instead of a wall of Amazon links.
- New `summary` attribute: plain sentences made for announcements and AI prompts ("Coming up: ... Out now: ...").
- New `combined` attribute: one merged list with repeats combined (two people following the same artist show once, with `from` listing who), plus `combined_count` and `upcoming_count`. muspy entries carry `artist`, `release`, `kind`, `date` and `upcoming`.
- Each source now also has a `count`.
- "Coming up" turns into "Out now" at midnight on its own.
- **Heads up:** `summary` inside each entry is now plain text, not HTML. If a card used the HTML links from it, use `combined` or the original feed sensor for those.

## 3.2.0
- New: optionally add a Spotify playlist (New Music Friday by default, or any public playlist) as one more source in the merged sensor. No Spotify account, developer app or API key needed.
- Configure now also lets you switch the Spotify source on or off and change the playlist and song limit.
- Existing merges keep working unchanged; the Spotify source is off until you turn it on.
- Added automated tests that run the integration inside Home Assistant.

## 3.1.1
- Replaced personal names and defaults with generic placeholders.
