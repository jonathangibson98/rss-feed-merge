# RSS Feed Merge

A Home Assistant custom integration that combines multiple RSS/news feed sensors into one.

Pick your feed sensors in the UI, name the merge, and you get a sensor (like `sensor.all_news_feeds`) holding every article from all of them. Want a separate one for sports, local news, tech? Run setup again and make as many merges as you want. It's built for dashboards, markdown cards, and AI/LLM automations that need one list of headlines instead of five.

**New in 3.2:** you can also add a Spotify playlist (like **New Music Friday**) as one more source, so your new-music RSS feeds and this week's new releases land in a single sensor.

This started life as an AppDaemon app and was rebuilt as a proper integration, so there's no AppDaemon dependency, no YAML to edit, and no restart needed to change your feeds.

## Features

- Set up and configured entirely from the UI (no YAML)
- **Add as many merges as you want**, each with its own name, feeds, and sensor
- Change your feed list anytime with **Configure**, and it reloads on its own
- Updates instantly whenever any source feed updates
- One sensor with the total article count as its state and the articles grouped by source in a `sources` attribute
- Keeps only each article's title and summary
- **Readable by default:** HTML is stripped from summaries, and muspy new-release feeds are turned into clean artist / release / date entries
- A ready-to-read `summary` for announcements and AI prompts, and one `combined` list with repeats merged
- Skips any feed that's unavailable or has no entries instead of breaking
- **Optional Spotify playlist as a source** (New Music Friday by default, or any public playlist), no Spotify account, developer app or API key needed

## Requirements

- Home Assistant 2024.8 or newer
- Source sensors that expose an `entries` attribute containing a list of articles (for example, sensors from the [Feedparser](https://github.com/custom-components/feedparser) custom integration)

## Installation

### HACS (custom repository)

1. In HACS, open the three-dot menu and choose **Custom repositories**.
2. Add `https://github.com/YOUR_USERNAME/rss-feed-merge` with category **Integration**.
3. Search for **RSS Feed Merge**, install it, and restart Home Assistant.

### Manual

1. Download this repo.
2. Copy the `custom_components/rss_feed_merge` folder into your Home Assistant `/config/custom_components/` directory.
3. Restart Home Assistant (a full restart, not a reload).

## Setup

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **RSS Feed Merge**.
3. Give the merge a name (this becomes the sensor name) and select the feed sensors you want combined.
4. Want Spotify's New Music Friday in there too? Switch on **Add a Spotify playlist**. The playlist box already holds New Music Friday; paste any other public playlist link (or ID) to use that instead, and set how many songs to keep (1-100).
5. Want another merge? Repeat steps 1-4 with a different name.

To change the feeds for a merge later, open that entry and click **Configure**. To rename one, delete it and re-add it.

## What you get

| Entity | State | Attributes |
|---|---|---|
| `sensor.<your merge name>` (e.g. `sensor.all_news_feeds`, `sensor.new_music_feeds`) | Total number of entries across that merge's feeds | see below |

| Attribute | What it is |
|---|---|
| `summary` | Plain sentences, ready to read aloud or paste into an AI prompt |
| `sources` | One section per feed, each with `name`, `entity_id`, `count` and `entries` (`title`, `summary`) |
| `combined` | Everything in one list, repeats merged (`from` lists which feeds had it) |
| `combined_count`, `upcoming_count` | Numbers |

Example `summary` for a merge of two people's muspy feeds plus New Music Friday:

```text
Coming up: Starset: r e v e l a t 1 0 n s (Album, Dec 4) [Jon]; Ice Nine Kills: Every Flick (Album, 2027) [Jon, MJ].
Out now: 21 Savage: Cookin (Single, Nov 23) [Jon, MJ]; Latto: 50 Bands (Single, Nov 23) [MJ].
Spotify - New Music Friday: Bichote by Anuel AA; Burn This Shit Down by Travis Scott; ...
```

The [names] only show when you merge more than one feed. Long lists are cut to 8 per line, with "and N more".

Each entry in `sources` looks like this (HTML is gone, long text is trimmed):

```yaml
sources:
  - name: Local News            # the feed sensor's friendly name
    entity_id: sensor.local_news
    count: 12
    entries:
      - title: Headline here
        summary: Short summary here
```

Entries in `combined` carry the same `title` and `summary`, plus `from`. If the feed is muspy new-release emails, they also get `artist`, `release`, `kind` (Album, Single, EP...), `date` and `upcoming`:

```yaml
combined:
  - title: Starset - r e v e l a t 1 0 n s
    summary: Album, coming Dec 4
    artist: Starset
    release: r e v e l a t 1 0 n s
    kind: Album
    date: "2026-12-04"
    upcoming: true
    from: [Jon's New Music]
```

Dated entries come first, newest date first, then entries with no date (like Spotify songs). "Coming up" flips to "Out now" at midnight by itself.

A Spotify playlist shows up as one more section at the end. The song is the `title`, the artists are the `summary`, and each song also carries its `uri` so you can hand it to `media_player.play_media`.

## Example: markdown card

Each feed gets its own heading:

```yaml
type: markdown
content: >
  {% for s in state_attr('sensor.all_news_feeds', 'sources') or [] %}
  ## {{ s.name }}
  {% for e in s.entries[:5] %}
  **{{ e.title }}**

  {{ e.summary }}

  {% endfor %}
  {% endfor %}
```

## About the Spotify source

Spotify shut its official Web API to its own editorial playlists (like New Music Friday) for apps created since late 2024, and tightened developer mode again in 2026. So this doesn't use the API at all. It reads the same public page Spotify uses for its website embeds, which needs no login.

- It refreshes every 6 hours, which is plenty for a playlist that changes on Fridays. It also fetches once whenever the integration starts or you change the settings.
- If Spotify is unreachable or the page changes shape, the sensor keeps the last songs it got, your RSS feeds keep working, and the log gets one warning (not one per refresh).
- Spotify's page lists up to 100 songs, so that's the most you can keep.
- This is an unofficial route. If Spotify ever changes that page, this part could stop working until the integration is updated. Nothing else is affected.
- Playlists that aren't public won't load.

Example card showing this week's songs:

```yaml
type: markdown
content: >
  {% for s in state_attr('sensor.new_music', 'sources') or [] if s.entity_id.startswith('spotify:') %}
  ## {{ s.name }}
  {% for e in s.entries[:10] %}
  **{{ e.title }}** - {{ e.summary }}

  {% endfor %}
  {% endfor %}
```

## Good to know

- **`sources` keeps each feed's own order** and isn't de-duplicated. Use `combined` when you want repeats merged and dates sorted.
- **Recorder size limit.** Home Assistant won't store attributes over 16 KB in the database, and a lot of feeds can still go past that even with only titles and summaries. The sensor still works live, but you'd get a warning in the log. Excluding it from the recorder is cheap insurance and keeps your database lean:

  ```yaml
  recorder:
    exclude:
      entities:
        - sensor.all_news_feeds
        - sensor.sports_news   # add each merge sensor you create
  ```

  If you already have a `recorder:` section, add only the `exclude:` part under it.
- **Migrating from the AppDaemon app?** Remove or disable the old app before adding this integration, since both create `sensor.all_news_feeds`. Existing installs of this integration keep working as-is and keep their old sensor name.

## Troubleshooting

- **Integration doesn't appear in the Add Integration list:** Make sure the folder is named `rss_feed_merge` (underscores, not dashes) and that you did a full restart.
- **Sensor shows 0:** The selected sensors need an `entries` attribute with a list in it. Check them in Developer Tools → States.
- **Want more detail:** Add this to `configuration.yaml`, restart, and check the log:

  ```yaml
  logger:
    logs:
      custom_components.rss_feed_merge: debug
  ```

## Development

```bash
pip install pytest-homeassistant-custom-component
pytest
```

## Contributing

Bug reports and pull requests are welcome. Open an issue and include your Home Assistant version and any relevant log output.

## License

MIT (add a `LICENSE` file to match).
