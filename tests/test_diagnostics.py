"""Test the downloadable Koito diagnostics."""

from dataclasses import replace
from unittest.mock import AsyncMock

from aiokoito import KoitoConnectionError
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator

from homeassistant.core import HomeAssistant


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    mock_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Return useful status without credentials, URLs or listening history."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    expected = {
        "entry": {"state": "loaded", "version": 1, "minor_version": 1},
        "coordinator": {
            "last_update_success": True,
            "has_data": True,
            "playback_data_available": True,
            "last_error_type": None,
            "http_status": None,
            "retry_after": None,
        },
    }
    assert (
        await get_diagnostics_for_config_entry(hass, hass_client, mock_config_entry)
        == expected
    )

    mock_client.async_fetch_data.side_effect = KoitoConnectionError(
        "Private server https://koito.example/old-key", status=429, retry_after=120
    )
    await mock_config_entry.runtime_data.async_refresh()
    expected["coordinator"] = {
        "last_update_success": False,
        "has_data": True,
        "playback_data_available": True,
        "last_error_type": "KoitoConnectionError",
        "http_status": 429,
        "retry_after": 120,
    }
    assert (
        await get_diagnostics_for_config_entry(hass, hass_client, mock_config_entry)
        == expected
    )

    mock_client.async_fetch_data.side_effect = None
    mock_client.async_fetch_data.return_value = replace(
        mock_client.async_fetch_data.return_value, now_playing=None
    )
    await mock_config_entry.runtime_data.async_refresh()
    expected["coordinator"] = {
        "last_update_success": True,
        "has_data": True,
        "playback_data_available": False,
        "last_error_type": None,
        "http_status": None,
        "retry_after": None,
    }
    assert (
        await get_diagnostics_for_config_entry(hass, hass_client, mock_config_entry)
        == expected
    )


async def test_unloaded_diagnostics(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Return entry status even without a runtime coordinator."""
    from custom_components.koito.diagnostics import async_get_config_entry_diagnostics

    mock_config_entry.add_to_hass(hass)
    assert await async_get_config_entry_diagnostics(hass, mock_config_entry) == {
        "entry": {"state": "not_loaded", "version": 1, "minor_version": 1},
        "coordinator": None,
    }
