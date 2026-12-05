"""Provide privacy-safe diagnostics for Koito."""

from typing import Any

from aiokoito import KoitoConnectionError

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .coordinator import KoitoConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: KoitoConfigEntry
) -> dict[str, Any]:
    """Return only allowlisted status fields, omitting all private data."""
    result: dict[str, Any] = {
        "entry": {
            "state": entry.state.value,
            "version": entry.version,
            "minor_version": entry.minor_version,
        },
        "coordinator": None,
    }
    if entry.state is not ConfigEntryState.LOADED:
        return result

    coordinator = entry.runtime_data
    error = None if coordinator.last_update_success else coordinator.last_exception
    cause = error.__cause__ if error is not None else None
    result["coordinator"] = {
        "last_update_success": coordinator.last_update_success,
        "has_data": coordinator.data is not None,
        "playback_data_available": (
            coordinator.data is not None and coordinator.data.now_playing is not None
        ),
        "last_error_type": type(cause or error).__name__ if error is not None else None,
        "http_status": cause.status if isinstance(cause, KoitoConnectionError) else None,
        "retry_after": (
            cause.retry_after if isinstance(cause, KoitoConnectionError) else None
        ),
    }
    return result
