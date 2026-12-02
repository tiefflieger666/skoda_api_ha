"""Repair warning before the API key expires."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.skoda_api_ha.const import CONF_KEY_EXPIRY_WARNING, DOMAIN
from custom_components.skoda_api_ha.coordinator import key_expiry_issue_id
from custom_components.skoda_api_ha.key_change import key_expiry_warning_at

from .conftest import setup_integration
from .const import QUOTA_HEADERS, VEHICLE_URL, vehicle_body
from .test_store import add_listener

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

# X-API-Key-Expires-At in QUOTA_HEADERS.
EXPIRY = datetime(2027, 5, 1, tzinfo=UTC)
WARN_AT = EXPIRY - timedelta(days=7)
RENEWED_HEADERS = {**QUOTA_HEADERS, "X-API-Key-Expires-At": "2027-11-01T00:00:00Z"}


def _issue(hass: HomeAssistant, entry: MockConfigEntry) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(
        DOMAIN, key_expiry_issue_id(entry.entry_id)
    )


async def _setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    now: datetime,
) -> None:
    freezer.move_to(now)
    aioclient_mock.get(VEHICLE_URL, json=vehicle_body(), headers=QUOTA_HEADERS)
    await setup_integration(hass, entry)


def test_warning_starts_seven_days_before() -> None:
    """The warning window is 7 days."""
    assert key_expiry_warning_at(EXPIRY) == datetime(2027, 4, 24, tzinfo=UTC)


async def test_no_warning_before_window(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """More than 7 days left: no repair issue."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, WARN_AT - timedelta(hours=1)
    )
    assert _issue(hass, config_entry) is None


async def test_warning_on_setup_inside_window(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Inside the window the setup (also a restart) creates the warning."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, WARN_AT + timedelta(days=1)
    )
    issue = _issue(hass, config_entry)
    assert issue is not None
    assert issue.translation_key == "key_expiring"
    assert issue.severity is ir.IssueSeverity.WARNING
    assert not issue.is_fixable
    assert issue.translation_placeholders["name"] == config_entry.title
    assert issue.translation_placeholders["expires"].startswith("2027-0")


async def test_warning_appears_by_timer_without_request(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A long running HA gets the warning at the start of the window.

    Also with no regular updates and without any request.
    """
    await _setup(
        hass, aioclient_mock, config_entry, freezer, WARN_AT - timedelta(hours=1)
    )
    hass.config_entries.async_update_entry(
        config_entry, options={**config_entry.options, "polls_per_hour": 0}
    )
    await hass.async_block_till_done()
    aioclient_mock.clear_requests()
    freezer.move_to(WARN_AT + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    issue = _issue(hass, config_entry)
    assert issue is not None
    assert issue.translation_key == "key_expiring"
    assert aioclient_mock.call_count == 0

    # At the expiry the warning turns into an error.
    freezer.move_to(EXPIRY + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    issue = _issue(hass, config_entry)
    assert issue is not None
    assert issue.translation_key == "key_expired"
    assert issue.severity is ir.IssueSeverity.ERROR


async def test_option_off_removes_warning(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Turning the option off removes the warning, on again brings it back."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, WARN_AT + timedelta(days=1)
    )
    assert _issue(hass, config_entry) is not None
    hass.config_entries.async_update_entry(
        config_entry,
        options={**config_entry.options, CONF_KEY_EXPIRY_WARNING: False},
    )
    await hass.async_block_till_done()
    assert _issue(hass, config_entry) is None
    hass.config_entries.async_update_entry(
        config_entry,
        options={**config_entry.options, CONF_KEY_EXPIRY_WARNING: True},
    )
    await hass.async_block_till_done()
    assert _issue(hass, config_entry) is not None


async def test_option_off_on_setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """With the option off no warning is created at all."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        title=config_entry.title,
        unique_id=config_entry.unique_id,
        data=dict(config_entry.data),
        options={**config_entry.options, CONF_KEY_EXPIRY_WARNING: False},
    )
    await _setup(
        hass, aioclient_mock, config_entry, freezer, WARN_AT + timedelta(days=1)
    )
    assert _issue(hass, config_entry) is None


async def test_renewed_key_removes_warning(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A later expiry from the next GET (renewed key) removes the warning."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, WARN_AT + timedelta(days=1)
    )
    add_listener(config_entry)
    assert _issue(hass, config_entry) is not None
    aioclient_mock.clear_requests()
    aioclient_mock.get(VEHICLE_URL, json=vehicle_body(), headers=RENEWED_HEADERS)
    await config_entry.runtime_data.coordinator.async_manual_refresh()
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 1
    assert _issue(hass, config_entry) is None


async def test_remove_entry_deletes_warning(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Removing the vehicle removes its warning."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, WARN_AT + timedelta(days=1)
    )
    assert _issue(hass, config_entry) is not None
    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, config_entry) is None
