"""Entities for every saved charging profile (user 2026-12-03)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.skoda_api_ha import commands as cmd
from custom_components.skoda_api_ha.entity import profile_value
from custom_components.skoda_api_ha.profiles import ProfileTracker, profile_slots

from .conftest import setup_integration
from .const import QUOTA_HEADERS, VEHICLE_URL, VIN, full_vehicle, profile

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

NOW = datetime(2026, 11, 23, 10, 0, tzinfo=UTC)
COMMAND_HEADERS = {"RateLimit-Remaining": "10", "RateLimit-Reset": "1700"}
PLATFORMS = [Platform.NUMBER, Platform.SWITCH, Platform.TIME]
CAR = "fiction_car"
HOME = "fiction_home"
WORK = "fiction_work"


def _work(pid: int = 7) -> dict[str, Any]:
    item = profile(pid)
    item["name"] = "FICTION WORK"
    item["settings"]["targetStateOfChargeInPercent"] = 60
    item["settings"]["maxChargingCurrent"] = "MAXIMUM"
    item["preferredChargingTimes"] = item["preferredChargingTimes"][:1]
    return item


def _vehicle(*profiles: dict[str, Any]) -> dict[str, Any]:
    vehicle = full_vehicle()
    vehicle["chargingProfiles"]["profiles"] = list(profiles)
    return vehicle


async def _setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    vehicle: dict[str, Any],
) -> None:
    freezer.move_to(NOW)
    aioclient_mock.get(VEHICLE_URL, json={"vehicle": vehicle}, headers=QUOTA_HEADERS)
    with patch("custom_components.skoda_api_ha.PLATFORMS", PLATFORMS):
        await setup_integration(hass, entry)
    aioclient_mock.clear_requests()


async def _get(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    vehicle: dict[str, Any],
) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(VEHICLE_URL, json={"vehicle": vehicle}, headers=QUOTA_HEADERS)
    freezer.tick(timedelta(minutes=5))
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    aioclient_mock.clear_requests()


def test_profile_commands_by_id() -> None:
    """A saved profile is changed by its id, also away from it."""
    vehicle = _vehicle(profile(4), _work())
    command = cmd.profile_setting(vehicle, "target_soc", 70, 7)
    assert command.path == "/charging-profiles/7"
    assert command.profile_id == 7
    assert command.body["name"] == "FICTION WORK"
    assert command.body["settings"]["targetStateOfChargeInPercent"] == 70
    # Without an id: the profile of the current position (4).
    assert cmd.profile_setting(vehicle, "target_soc", 70).profile_id == 4
    with pytest.raises(cmd.CommandError) as err:
        cmd.profile_setting(vehicle, "target_soc", 70, 9)
    assert err.value.reason == "no_profile"
    broken = _work()
    del broken["timers"]
    with pytest.raises(cmd.CommandError) as err:
        cmd.profile_by_id(_vehicle(broken), 7)
    assert err.value.reason == "profile_incomplete"
    assert profile_value(vehicle, "target_soc", 7) == 60
    assert profile_value(vehicle, "target_soc", 9) is None
    assert profile_slots(_work()) == 1
    assert profile_slots({"preferredChargingTimes": None}) == 0


def test_tracker_counts_each_get_once() -> None:
    """Two GETs without the profile remove it; a GET without a list does not."""
    tracker = ProfileTracker()
    assert tracker.known() == set()
    tracker.added["number"] = {4, 7}
    only_home = _vehicle(profile(4))
    assert tracker.gone(only_home, None) == []
    assert tracker.gone(only_home, NOW) == []
    assert tracker.gone(only_home, NOW) == []  # same GET again
    assert tracker.gone({"chargingProfiles": {}}, NOW + timedelta(minutes=1)) == []
    assert tracker.gone(_vehicle(), NOW + timedelta(minutes=1, seconds=30)) == []
    assert tracker.gone(only_home, NOW + timedelta(minutes=2)) == [7]
    tracker.forget(7)
    assert tracker.known() == {4}


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_entities_per_profile(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Every saved profile gets its own entities; only existing time slots."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), _work())
    )
    assert hass.states.get(f"number.{CAR}_{WORK}_target_charge").state == "60"
    assert hass.states.get(f"number.{CAR}_{HOME}_target_charge").state == "80"
    assert hass.states.get(f"switch.{CAR}_{WORK}_reduced_current").state == "off"
    assert hass.states.get(f"time.{CAR}_{WORK}_charging_time_1_from") is not None
    assert hass.states.get(f"time.{CAR}_{WORK}_charging_time_2_from") is None
    assert hass.states.get(f"switch.{CAR}_{WORK}_charging_time_2") is None
    assert hass.states.get(f"switch.{CAR}_{HOME}_charging_time_2").state == "on"
    # The location entities stay as they are.
    assert hass.states.get(f"number.{CAR}_profile_target_charge").state == "80"


async def test_times_of_saved_profiles_disabled_by_default(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    entity_registry: er.EntityRegistry,
) -> None:
    """Preferred times of a saved profile start disabled, the rest enabled."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), _work())
    )
    prefix = f"{VIN}_profile_7_"
    enabled = {
        e.unique_id.removeprefix(prefix): e.disabled_by is None
        for e in er.async_entries_for_config_entry(
            entity_registry, config_entry.entry_id
        )
        if e.unique_id.startswith(prefix)
    }
    assert enabled == {
        "profile_target_soc": True,
        "profile_min_soc": True,
        "reduced_current": True,
        "auto_unlock_plug": True,
        "charging_time_1": False,
        "charging_time_1_start": False,
        "charging_time_1_end": False,
    }


async def test_change_saved_profile(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A change sends that whole profile; pending shows only on its entity."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), _work())
    )
    freezer.tick(timedelta(seconds=30))
    aioclient_mock.put(
        f"{VEHICLE_URL}/charging-profiles/7", status=202, headers=COMMAND_HEADERS
    )
    work = f"number.{CAR}_{WORK}_target_charge"
    await hass.services.async_call(
        "number", "set_value", {"entity_id": work, "value": 70}, blocking=True
    )
    await hass.async_block_till_done()
    ((method, url, body, _),) = aioclient_mock.mock_calls
    assert (method, str(url)) == ("PUT", f"{VEHICLE_URL}/charging-profiles/7")
    assert body["name"] == "FICTION WORK"
    assert body["settings"]["targetStateOfChargeInPercent"] == 70
    assert hass.states.get(work).attributes["pending"] == 70
    # Same setting of another profile and of the location: not pending.
    for other in (
        f"number.{CAR}_{HOME}_target_charge",
        f"number.{CAR}_profile_target_charge",
    ):
        assert hass.states.get(other).attributes["pending"] is None

    # The next GET confirms it.
    changed = _work()
    changed["settings"]["targetStateOfChargeInPercent"] = 70
    await _get(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), changed)
    )
    assert hass.states.get(work).state == "70"
    assert hass.states.get(work).attributes["pending"] is None


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_change_saved_profile_switch_and_time(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Switch and time of a saved profile send that profile."""
    await _setup(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), _work())
    )
    freezer.tick(timedelta(seconds=30))
    url = f"{VEHICLE_URL}/charging-profiles/7"
    aioclient_mock.put(url, status=202, headers=COMMAND_HEADERS)
    switch = f"switch.{CAR}_{WORK}_reduced_current"
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": switch}, blocking=True
    )
    await hass.async_block_till_done()
    assert aioclient_mock.mock_calls[-1][2]["settings"]["maxChargingCurrent"] == (
        "REDUCED"
    )
    assert hass.states.get(switch).attributes["pending"] == "on"
    assert (
        hass.states.get(f"switch.{CAR}_{HOME}_reduced_current").attributes["pending"]
        is None
    )

    changed = _work()
    changed["settings"]["maxChargingCurrent"] = "REDUCED"
    await _get(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), changed)
    )
    freezer.tick(timedelta(seconds=10))
    aioclient_mock.put(url, status=202, headers=COMMAND_HEADERS)
    await hass.services.async_call(
        "time",
        "set_value",
        {"entity_id": f"time.{CAR}_{WORK}_charging_time_1_to", "time": "16:30"},
        blocking=True,
    )
    await hass.async_block_till_done()
    times = aioclient_mock.mock_calls[-1][2]["preferredChargingTimes"]
    assert (times[0]["startTime"], times[0]["endTime"]) == ("14:01", "16:30")


async def test_new_and_deleted_profiles(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    entity_registry: er.EntityRegistry,
) -> None:
    """New profile: entities after its first GET. Deleted: gone after two GETs."""
    await _setup(hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4)))
    work = f"number.{CAR}_{WORK}_target_charge"
    assert hass.states.get(work) is None

    await _get(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), _work())
    )
    assert hass.states.get(work).state == "60"

    # Profile list unavailable: nothing changes.
    no_list = full_vehicle()
    del no_list["chargingProfiles"]
    await _get(hass, aioclient_mock, config_entry, freezer, no_list)
    assert entity_registry.async_get(work) is not None

    # First GET without it: unavailable, a change is refused.
    await _get(hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4)))
    assert hass.states.get(work).state == STATE_UNAVAILABLE
    assert entity_registry.async_get(work) is not None
    coordinator = config_entry.runtime_data.coordinator
    with pytest.raises(ServiceValidationError):
        coordinator.check_command(lambda v: cmd.profile_setting(v, "target_soc", 70, 7))

    # Second GET without it: removed.
    await _get(hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4)))
    assert entity_registry.async_get(work) is None
    assert hass.states.get(work) is None
    assert hass.states.get(f"number.{CAR}_{HOME}_target_charge").state == "80"

    # It comes back (same id): fresh entities.
    await _get(
        hass, aioclient_mock, config_entry, freezer, _vehicle(profile(4), _work())
    )
    assert hass.states.get(work).state == "60"


async def test_empty_list_keeps_entities(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    entity_registry: er.EntityRegistry,
) -> None:
    """An empty profile list (seen 2026-12-24) makes unavailable, never removes."""
    both = _vehicle(profile(4), _work())
    await _setup(hass, aioclient_mock, config_entry, freezer, both)
    work = f"number.{CAR}_{WORK}_target_charge"
    home = f"number.{CAR}_{HOME}_target_charge"
    for _ in range(4):
        await _get(hass, aioclient_mock, config_entry, freezer, _vehicle())
        for entity_id in (work, home):
            assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
            assert entity_registry.async_get(entity_id) is not None

    await _get(hass, aioclient_mock, config_entry, freezer, both)
    assert hass.states.get(work).state == "60"
    assert hass.states.get(home).state == "80"


async def test_no_profile_entities_without_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Without updateChargingProfile there are no saved profile entities."""
    vehicle = _vehicle(profile(4), _work())
    vehicle["operations"] = [
        op for op in vehicle["operations"] if op.get("name") != cmd.OP_PROFILE
    ]
    await _setup(hass, aioclient_mock, config_entry, freezer, vehicle)
    assert hass.states.get(f"number.{CAR}_{WORK}_target_charge") is None
