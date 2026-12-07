"""Parking alert (user 2026-12-03)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.const import Platform
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.skoda_api_ha import parking
from custom_components.skoda_api_ha.const import (
    CONF_ALERT_CRITICAL,
    CONF_ALERT_DELAY,
    CONF_ALERT_SAFE_ZONES,
    CONF_ALERT_TARGETS,
    CONF_ALERT_WINDOWS,
)
from custom_components.skoda_api_ha.parking_alert import CRITICAL_DATA

from .conftest import setup_integration
from .const import QUOTA_HEADERS, VEHICLE_URL, full_vehicle

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant, ServiceCall
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

NOW = datetime(2026, 11, 23, 10, 0, tzinfo=UTC)
PHONE = "notify.mobile_app_phone"
SENSOR = "binary_sensor.fiction_car_parked_not_secured"


def _car(
    *,
    locked: str = "YES",
    windows: str = "CLOSED",
    parked: bool = True,
    captured: datetime = NOW,
    **overall: str,
) -> dict[str, Any]:
    vehicle = full_vehicle()
    status = vehicle["status"]
    status["overall"].update(
        {"locked": locked, "doorsLocked": locked, "windows": windows, **overall}
    )
    if locked != "YES":
        status["overall"]["reliableLockStatus"] = (
            "UNLOCKED" if locked == "NO" else locked
        )
    status["carCapturedTimestamp"] = captured.isoformat()
    vehicle["parkingPosition"]["state"] = "PARKED" if parked else "IN_MOTION"
    return vehicle


# --- Rules -------------------------------------------------------------------


def test_reasons() -> None:
    """Only reported values count; missing lock data is unknown."""
    assert parking.unsecured_reasons(_car(), check_windows=True) == []
    assert parking.unsecured_reasons(
        _car(locked="NO", windows="OPEN"), check_windows=True
    ) == ["unlocked", "windows_open"]
    assert parking.unsecured_reasons(_car(windows="OPEN"), check_windows=False) == []
    vehicle = _car(doors="OPEN")
    vehicle["status"]["detail"].update(
        {"trunk": "OPEN", "bonnet": "OPEN", "sunroof": "OPEN"}
    )
    assert parking.unsecured_reasons(vehicle, check_windows=True) == [
        "doors_open",
        "trunk_open",
        "bonnet_open",
        "sunroof_open",
    ]
    unknown = _car(locked="UNKNOWN")
    assert parking.unsecured_reasons(unknown, check_windows=True) == ["lock_unknown"]
    assert not parking.is_critical(["lock_unknown"])
    assert parking.unsecured_reasons({}, check_windows=True) == ["lock_unknown"]
    assert parking.captured_at({"status": {"carCapturedTimestamp": "bad"}}) is None
    assert parking.captured_at({"status": {"carCapturedTimestamp": 1}}) is None
    assert (
        parking.captured_at({"status": {"carCapturedTimestamp": "2026-11-23T10:00"}})
        is None
    )


def test_incident_steps() -> None:
    """Start at the vehicle's report, alert once after the delay, end when secured."""
    rule = {
        "delay": timedelta(minutes=5),
        "interval": timedelta(minutes=5),
        "check_windows": True,
    }
    open_car = _car(locked="NO", captured=NOW - timedelta(minutes=2))
    step = parking.evaluate(None, open_car, NOW, **rule)
    assert step.incident == parking.Incident(NOW - timedelta(minutes=2))
    assert step.recheck_at == NOW + timedelta(minutes=3)
    assert not step.alert
    step = parking.evaluate(step.incident, open_car, NOW + timedelta(minutes=3), **rule)
    assert step.alert
    assert step.incident.alerted
    again = parking.evaluate(
        step.incident, open_car, NOW + timedelta(minutes=9), **rule
    )
    assert not again.alert
    assert again.incident == step.incident
    assert parking.evaluate(again.incident, _car(), NOW, **rule).incident is None
    assert (
        parking.evaluate(
            again.incident, _car(locked="NO", parked=False), NOW, **rule
        ).incident
        is None
    )
    # An old report: the incident starts at the GET.
    old = _car(locked="NO", captured=NOW - timedelta(hours=1))
    assert parking.evaluate(None, old, NOW, **rule).incident.started_at == NOW
    # Delay 0: at once.
    assert parking.evaluate(None, old, NOW, **{**rule, "delay": timedelta()}).alert


def test_incident_store_form() -> None:
    """Stored incidents survive a restart; damaged ones are dropped."""
    incident = parking.Incident(NOW, alerted=True)
    assert parking.Incident.from_dict(incident.as_dict()) == incident
    for bad in (None, {}, {"started_at": "x"}, {"started_at": "2026-11-23T10:00"}):
        assert parking.Incident.from_dict(bad) is None


# --- Home Assistant ----------------------------------------------------------


@pytest.fixture
def notify(hass: HomeAssistant) -> list[ServiceCall]:
    """Record the calls of the phone (Companion app) notify action."""
    return async_mock_service(hass, "notify", "mobile_app_phone")


async def _setup(  # noqa: PLR0913, PLR0917
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    options: dict[str, Any],
    vehicle: dict[str, Any] | None = None,
) -> None:
    freezer.move_to(NOW)
    await async_setup_component(hass, "zone", {})
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={**entry.options, **options})
    aioclient_mock.get(
        VEHICLE_URL, json={"vehicle": vehicle or _car()}, headers=QUOTA_HEADERS
    )
    with patch("custom_components.skoda_api_ha.PLATFORMS", [Platform.BINARY_SENSOR]):
        await setup_integration(hass, entry)


async def _get(  # noqa: PLR0913, PLR0917
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    vehicle: dict[str, Any],
    minutes: float = 5,
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(VEHICLE_URL, json={"vehicle": vehicle}, headers=QUOTA_HEADERS)
    freezer.tick(timedelta(minutes=minutes))
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_alert_after_delay_once(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    notify: list[ServiceCall],
) -> None:
    """Unlocked with open windows: one critical alert after the delay."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, {CONF_ALERT_TARGETS: [PHONE]}
    )
    bad = _car(locked="NO", windows="OPEN", captured=NOW + timedelta(minutes=5))
    await _get(hass, aioclient_mock, config_entry, freezer, bad)
    assert hass.states.get(SENSOR).state == "on"
    assert hass.states.get(SENSOR).attributes["reasons"] == [
        "unlocked",
        "windows_open",
    ]
    assert notify == []

    # The delay ends: the latest GET still shows it.
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(notify) == 1
    data = notify[0].data
    assert data["title"] == "FICTION CAR: parked, not secured"
    # Local time of the test instance (US/Pacific).
    assert data["message"] == (
        "FICTION CAR is parked at Fiction Street 1, 1000 Nowhere: not locked, "
        "windows are open. Last report from the vehicle at 02:05."
    )
    assert data["data"] == CRITICAL_DATA

    # Still unsecured at the next GETs: no second alert.
    await _get(hass, aioclient_mock, config_entry, freezer, bad)
    await _get(hass, aioclient_mock, config_entry, freezer, bad)
    assert len(notify) == 1

    # Secured, then unsecured again: a new incident, a new alert.
    await _get(hass, aioclient_mock, config_entry, freezer, _car())
    assert hass.states.get(SENSOR).state == "off"
    await _get(hass, aioclient_mock, config_entry, freezer, bad)
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(notify) == 2


async def test_secured_within_delay_no_alert(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    notify: list[ServiceCall],
) -> None:
    """Locked before the delay ended: nothing is sent."""
    await _setup(
        hass,
        aioclient_mock,
        config_entry,
        freezer,
        {CONF_ALERT_TARGETS: [PHONE], CONF_ALERT_DELAY: 10},
    )
    await _get(hass, aioclient_mock, config_entry, freezer, _car(locked="NO"))
    await _get(hass, aioclient_mock, config_entry, freezer, _car())
    freezer.tick(timedelta(minutes=20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert notify == []


async def test_zone_safe_zone_and_normal(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    notify: list[ServiceCall],
) -> None:
    """In a safe zone the alert is normal; the zone is named in the message."""
    plain = async_mock_service(hass, "notify", "family")
    hass.config.latitude, hass.config.longitude = 46.0, 14.5
    await _setup(
        hass,
        aioclient_mock,
        config_entry,
        freezer,
        {
            CONF_ALERT_TARGETS: [PHONE, "notify.family"],
            CONF_ALERT_DELAY: 0,
            CONF_ALERT_SAFE_ZONES: ["zone.home"],
        },
    )
    await _get(hass, aioclient_mock, config_entry, freezer, _car(locked="NO"))
    assert len(notify) == 1
    assert "data" not in notify[0].data
    assert (
        notify[0]
        .data["message"]
        .startswith(
            "FICTION CAR is parked in test home (Fiction Street 1, 1000 Nowhere): "
            "not locked."
        )
    )
    assert len(plain) == 1


async def test_unknown_lock_is_not_critical(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    notify: list[ServiceCall],
) -> None:
    """Only an unknown lock state: a normal message that says so."""
    await _setup(
        hass,
        aioclient_mock,
        config_entry,
        freezer,
        {CONF_ALERT_TARGETS: [PHONE], CONF_ALERT_DELAY: 0},
    )
    vehicle = _car(locked="UNKNOWN")
    del vehicle["parkingPosition"]["formattedAddress"]
    await _get(hass, aioclient_mock, config_entry, freezer, vehicle)
    assert hass.states.get(SENSOR).state == "unknown"
    assert len(notify) == 1
    assert "data" not in notify[0].data
    assert (
        notify[0]
        .data["message"]
        .startswith("FICTION CAR is parked. The lock status is unknown")
    )


async def test_critical_off_and_bad_targets(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    notify: list[ServiceCall],
) -> None:
    """Critical off: normal push. A wrong target does not stop the others."""
    await _setup(
        hass,
        aioclient_mock,
        config_entry,
        freezer,
        {
            CONF_ALERT_TARGETS: ["light.kitchen", "notify.missing", PHONE],
            CONF_ALERT_DELAY: 0,
            CONF_ALERT_CRITICAL: False,
            CONF_ALERT_WINDOWS: False,
        },
    )
    await _get(hass, aioclient_mock, config_entry, freezer, _car(windows="OPEN"))
    assert notify == []  # windows not checked
    await _get(
        hass, aioclient_mock, config_entry, freezer, _car(locked="NO", windows="OPEN")
    )
    assert len(notify) == 1
    assert "data" not in notify[0].data
    assert "windows" not in notify[0].data["message"]


async def test_restart_does_not_alert_again(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    notify: list[ServiceCall],
) -> None:
    """The open incident is stored; stored data never alerts."""
    await _setup(
        hass,
        aioclient_mock,
        config_entry,
        freezer,
        {CONF_ALERT_TARGETS: [PHONE], CONF_ALERT_DELAY: 0},
    )
    bad = _car(locked="NO")
    await _get(hass, aioclient_mock, config_entry, freezer, bad)
    assert len(notify) == 1
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert len(notify) == 1
    await _get(hass, aioclient_mock, config_entry, freezer, bad)
    assert len(notify) == 1


async def test_off_without_targets_and_option_change(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    notify: list[ServiceCall],
) -> None:
    """No recipient: nothing. Adding one decides on the latest GET at once."""
    await _setup(hass, aioclient_mock, config_entry, freezer, {})
    await _get(hass, aioclient_mock, config_entry, freezer, _car(locked="NO"))
    assert config_entry.runtime_data.parking.incident is None
    hass.config_entries.async_update_entry(
        config_entry,
        options={
            **config_entry.options,
            CONF_ALERT_TARGETS: [PHONE],
            CONF_ALERT_DELAY: 0,
        },
    )
    await hass.async_block_till_done()
    assert len(notify) == 1
