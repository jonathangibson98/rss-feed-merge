"""Config flow for RSS Feed Merge."""
from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_FEEDS,
    CONF_NAME,
    CONF_PLAYLIST,
    CONF_SPOTIFY,
    CONF_SPOTIFY_LIMIT,
    DEFAULT_NAME,
    DEFAULT_PLAYLIST,
    DEFAULT_SPOTIFY_LIMIT,
    DOMAIN,
)
from .spotify import extract_playlist_id


def _feeds_selector() -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor", multiple=True)
    )


def _spotify_fields(current: dict) -> dict:
    return {
        vol.Required(
            CONF_SPOTIFY, default=current.get(CONF_SPOTIFY, False)
        ): bool,
        vol.Required(
            CONF_PLAYLIST, default=current.get(CONF_PLAYLIST, DEFAULT_PLAYLIST)
        ): str,
        vol.Required(
            CONF_SPOTIFY_LIMIT,
            default=current.get(CONF_SPOTIFY_LIMIT, DEFAULT_SPOTIFY_LIMIT),
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
    }


def _check_playlist(user_input: dict) -> dict[str, str]:
    """Only complain about the playlist when Spotify is actually switched on."""
    if user_input.get(CONF_SPOTIFY) and not extract_playlist_id(
        user_input.get(CONF_PLAYLIST, "")
    ):
        return {CONF_PLAYLIST: "invalid_playlist"}
    return {}


def _tidy(user_input: dict) -> dict:
    """Store the bare 22-character playlist id even if a link was pasted."""
    out = dict(user_input)
    out[CONF_PLAYLIST] = (
        extract_playlist_id(out.get(CONF_PLAYLIST, "")) or DEFAULT_PLAYLIST
    )
    return out


class RssFeedMergeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle setup. Run it as many times as you want, once per merge."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_playlist(user_input)
            if not errors:
                name = user_input[CONF_NAME].strip() or DEFAULT_NAME
                # One merge per name, so you can't accidentally make duplicates.
                await self.async_set_unique_id(name.lower())
                self._abort_if_unique_id_configured()
                data = _tidy(user_input)
                data[CONF_NAME] = name
                return self.async_create_entry(title=name, data=data)

        current = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_NAME, default=current.get(CONF_NAME, DEFAULT_NAME)
                ): str,
                vol.Required(
                    CONF_FEEDS, default=current.get(CONF_FEEDS, [])
                ): _feeds_selector(),
                **_spotify_fields(current),
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return RssFeedMergeOptionsFlow()


class RssFeedMergeOptionsFlow(config_entries.OptionsFlow):
    """Let you change the feed list for one merge later."""

    async def async_step_init(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_playlist(user_input)
            if not errors:
                return self.async_create_entry(data=_tidy(user_input))
        # Options win over the original setup values; old installs have none.
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            current.update(user_input)
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_FEEDS, default=current.get(CONF_FEEDS, [])
                ): _feeds_selector(),
                **_spotify_fields(current),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )
