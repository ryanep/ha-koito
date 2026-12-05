"""Test user-flow recovery, duplicate detection, and reauthentication."""

import asyncio
from unittest.mock import AsyncMock

from aiokoito import (
    KoitoAuthenticationError,
    KoitoConnectionError,
    KoitoResponseError,
    Summary,
)
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.koito.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.translation import async_get_translations

INPUT = {"url": "https://koito.example", "api_key": "key"}


@pytest.mark.usefixtures("mock_setup_entry", "mock_client")
async def test_full_flow(hass: HomeAssistant) -> None:
    """Create a normalized configuration through the flow manager."""
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert form["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(form["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id is None
    assert result["title"] == "koito.example"
    assert result["data"] == INPUT


@pytest.mark.parametrize(
    "url",
    [
        "invalid",
        "http://[",
        "http://example.test:bad",
        "https://user:password@example.test",
        "https://example.test?query=1",
        "https://example.test#fragment",
    ],
)
@pytest.mark.usefixtures("mock_setup_entry", "mock_client")
async def test_invalid_url_recovers(hass: HomeAssistant, url: str) -> None:
    """Recover from invalid connection input."""
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    error = await hass.config_entries.flow.async_configure(
        form["flow_id"], {**INPUT, "url": url}
    )
    assert error["errors"] == {"base": "invalid_url"}
    result = await hass.config_entries.flow.async_configure(form["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://koito.example:443/", "https://koito.example"),
        ("http://koito.example:80/", "http://koito.example"),
        ("http://[::1]:8484/", "http://[::1]:8484"),
    ],
)
@pytest.mark.usefixtures("mock_setup_entry", "mock_client")
async def test_normalization(hass: HomeAssistant, url: str, expected: str) -> None:
    """Normalize IPv6, default ports, and trailing slashes."""
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {**INPUT, "url": url}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["url"] == expected


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (KoitoAuthenticationError(), "invalid_auth"),
        (KoitoConnectionError(), "cannot_connect"),
        (KoitoResponseError(), "cannot_connect"),
        (RuntimeError("Unexpected validation failure"), "unknown"),
    ],
)
@pytest.mark.usefixtures("mock_setup_entry")
async def test_error_recovery(
    hass: HomeAssistant, mock_client: AsyncMock, failure: Exception, error: str
) -> None:
    """Finish setup after each supported protocol failure."""
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    mock_client.async_get_summary.side_effect = failure
    result = await hass.config_entries.flow.async_configure(form["flow_id"], INPUT)
    assert result["errors"] == {"base": error}
    translations = await async_get_translations(hass, "en", "config", {DOMAIN})
    assert translations.get(f"component.koito.config.error.{error}")
    mock_client.async_get_summary.side_effect = None
    result = await hass.config_entries.flow.async_configure(form["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.usefixtures("mock_client")
async def test_duplicate(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Reject an already configured server."""
    mock_config_entry.add_to_hass(hass)
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(form["flow_id"], INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.usefixtures("mock_setup_entry")
async def test_reject_invalid_key_with_public_summary(
    hass: HomeAssistant, mock_client: AsyncMock
) -> None:
    """Do not accept a key just because listening statistics are accessible."""
    mock_client.async_validate_api_key.side_effect = KoitoAuthenticationError()
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(form["flow_id"], INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert not hass.config_entries.async_entries(DOMAIN)
    mock_client.async_validate_api_key.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {**INPUT, "api_key": "new-key"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["api_key"] == "new-key"


@pytest.mark.usefixtures("mock_setup_entry")
async def test_reauth_reject_invalid_key_with_public_summary(
    hass: HomeAssistant,
    mock_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Keep the old credentials until the replacement key is validated."""
    mock_config_entry.add_to_hass(hass)
    mock_client.async_validate_api_key.side_effect = KoitoAuthenticationError()
    form = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": "invalid-key"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert mock_config_entry.data["api_key"] == "old-key"
    mock_client.async_validate_api_key.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": "new-key"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data["api_key"] == "new-key"


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (KoitoAuthenticationError(), "invalid_auth"),
        (KoitoConnectionError(), "cannot_connect"),
        (KoitoResponseError(), "cannot_connect"),
        (RuntimeError("Unexpected validation failure"), "unknown"),
    ],
)
@pytest.mark.usefixtures("mock_setup_entry")
async def test_reauth_recovery(
    hass: HomeAssistant,
    mock_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
    failure: Exception,
    error: str,
) -> None:
    """Replace credentials on the existing entry after an error."""
    mock_config_entry.add_to_hass(hass)
    form = await mock_config_entry.start_reauth_flow(hass)
    mock_client.async_get_summary.side_effect = failure
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": "new-key"}
    )
    assert result["errors"] == {"base": error}
    mock_client.async_get_summary.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": "new-key"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert result["translation_domain"] == "homeassistant"
    translations = await async_get_translations(hass, "en", "config", {"homeassistant"})
    assert translations.get(f"component.homeassistant.config.abort.{result['reason']}")
    assert mock_config_entry.data["api_key"] == "new-key"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


@pytest.mark.usefixtures("mock_setup_entry")
async def test_concurrent_duplicate(
    hass: HomeAssistant, mock_client: AsyncMock
) -> None:
    """Prevent duplicate entries across concurrent user flows."""
    ready = asyncio.Event()
    count = 0
    good = mock_client.async_get_summary.return_value

    async def validate(*args: object) -> Summary:
        nonlocal count
        count += 1
        if count == 2:
            ready.set()
        await ready.wait()
        return good

    mock_client.async_get_summary.side_effect = validate
    first = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    second = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    results = await asyncio.gather(
        hass.config_entries.flow.async_configure(first["flow_id"], INPUT),
        hass.config_entries.flow.async_configure(second["flow_id"], INPUT),
    )
    assert {result["type"] for result in results} == {
        FlowResultType.CREATE_ENTRY,
        FlowResultType.ABORT,
    }
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_reconfigure_preserves_entities(
    hass: HomeAssistant,
    mock_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Move an existing server without replacing its device or entities."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    before = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    identities = {entry.entity_id: entry.id for entry in before}
    assert before[0].device_id is not None
    device = device_registry.async_get(before[0].device_id)
    assert device is not None
    form = await mock_config_entry.start_reconfigure_flow(hass)
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"url": "https://NEW.example:443/"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert mock_config_entry.data == {
        "url": "https://new.example",
        "api_key": "old-key",
    }
    assert mock_config_entry.title == "Koito"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    after = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    assert {entry.entity_id: entry.id for entry in after} == identities
    updated_device = device_registry.async_get(device.id)
    assert updated_device is not None
    assert updated_device.configuration_url == "https://new.example"
    assert hass.states.get("sensor.koito_plays").state == "42"


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (KoitoAuthenticationError(), "invalid_auth"),
        (KoitoConnectionError(), "cannot_connect"),
        (KoitoResponseError(), "cannot_connect"),
        (RuntimeError("Unexpected validation failure"), "unknown"),
    ],
)
@pytest.mark.usefixtures("mock_setup_entry")
async def test_reconfigure_recovers_from_errors(
    hass: HomeAssistant,
    mock_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
    failure: Exception,
    error: str,
) -> None:
    """Validate URL and credentials before changing a configuration."""
    mock_config_entry.add_to_hass(hass)
    form = await mock_config_entry.start_reconfigure_flow(hass)
    invalid = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"url": "invalid", "api_key": "new-key"}
    )
    assert invalid["errors"] == {"base": "invalid_url"}
    mock_client.async_validate_api_key.side_effect = failure
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"url": "https://new.example", "api_key": "new-key"}
    )
    assert result["errors"] == {"base": error}
    assert mock_config_entry.data == {
        "url": "https://koito.example",
        "api_key": "old-key",
    }
    mock_client.async_validate_api_key.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"url": "https://new.example", "api_key": "new-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert mock_config_entry.data == {
        "url": "https://new.example",
        "api_key": "new-key",
    }


@pytest.mark.usefixtures("mock_setup_entry", "mock_client")
async def test_reconfigure_duplicate(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Do not allow a second entry for another configured server."""
    mock_config_entry.add_to_hass(hass)
    MockConfigEntry(
        domain=DOMAIN, data={"url": "https://other.example", "api_key": "other"}
    ).add_to_hass(hass)
    form = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"url": "https://OTHER.example:443/"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_config_entry.data["url"] == "https://koito.example"


@pytest.mark.usefixtures("mock_setup_entry", "mock_client")
async def test_reconfigure_same_url(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Allow a credential change without rejecting the entry itself."""
    mock_config_entry.add_to_hass(hass)
    form = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"url": "https://koito.example", "api_key": "new-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert mock_config_entry.data["api_key"] == "new-key"


@pytest.mark.usefixtures("mock_setup_entry")
async def test_reconfigure_concurrent_duplicate(
    hass: HomeAssistant,
    mock_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Recheck the destination after asynchronous validation."""
    mock_config_entry.add_to_hass(hass)
    summary = mock_client.async_get_summary.return_value

    async def validate() -> Summary:
        MockConfigEntry(
            domain=DOMAIN, data={"url": "https://new.example", "api_key": "other"}
        ).add_to_hass(hass)
        return summary

    mock_client.async_get_summary.side_effect = validate
    form = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"url": "https://new.example"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_config_entry.data["url"] == "https://koito.example"
