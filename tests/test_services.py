"""Action update_charging_profile (user 2026-12-03)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.const import Platform
from homeassistant.exceptions import ServiceValidationError

from custom_components.skoda_api_ha import commands as cmd
from custom_components.skoda_api_ha.const import DOMAIN
from custom_components.skoda_api_ha.services import changes_from_call

from .conftest import setup_integration
from .const import QUOTA_HEADERS, VEHICLE_URL, full_vehicle, profile

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMocker,
    )

pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")

NOW = datetime(2026, 11, 23, 10, 0, tzinfo=UTC)
COMMAND_HEADERS = {"RateLimit-Remaining": "10", "RateLimit-Reset": "1700"}
CAR = "fiction_car"


def _work(pid: int = 7) -> dict[str, Any]:
    item = profile(pid)
    item["name"] = "FICTION WORK"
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
    vehicle: dict[str, Any] | None = None,
) -> None:
    freezer.move_to(NOW)
    aioclient_mock.get(
        VEHICLE_URL,
        json={"vehicle": vehicle or _vehicle(profile(4), _work())},
        headers=QUOTA_HEADERS,
    )
    with patch(
        "custom_components.skoda_api_ha.PLATFORMS",
        [Platform.NUMBER, Platform.SWITCH, Platform.TIME, Platform.SENSOR],
    ):
        await setup_integration(hass, entry)
    aioclient_mock.clear_requests()
    freezer.tick(timedelta(seconds=30))


async def _act(hass: HomeAssistant, entity_id: str | list[str], **data: Any) -> None:
    await hass.services.async_call(
        DOMAIN,
        "update_charging_profile",
        {"entity_id": entity_id, **data},
        blocking=True,
    )
    await hass.async_block_till_done()


def test_changes_from_call() -> None:
    """Action fields become profile settings."""
    assert changes_from_call(
        {
            "target_soc": 80,
            "min_soc": 20,
            "reduced_current": False,
            "unlock_cable": True,
            "preferred_charging_times": [
                {"number": 1, "enabled": True, "start": "22:00:00", "end": "06:00"},
                {"number": 2, "enabled": False},
            ],
            "timers": [
                {"number": 1, "time": "07:30", "days": ["MONDAY"], "enabled": True},
                {"number": 2, "one_off_day": "SUNDAY"},
            ],
        }
    ) == {
        "target_soc": 80,
        "min_soc": 20,
        "max_current": "MAXIMUM",
        "auto_unlock": "PERMANENT",
        "time_1_enabled": True,
        "time_1": "22:00-06:00",
        "time_2_enabled": False,
        "timer_1_enabled": True,
        "timer_1_time": "07:30",
        "timer_1_days": ["MONDAY"],
        "timer_2_one_off_day": "SUNDAY",
    }


def test_profile_update_command() -> None:
    """Several settings and timers in one body; one setting = the entity command."""
    vehicle = _vehicle(profile(4), _work())
    command = cmd.profile_update(
        vehicle,
        {
            "target_soc": 90,
            "max_current": "MAXIMUM",
            "time_2": "23:00-05:30",
            "timer_1_days": ["friday", "monday", "monday"],
            "timer_1_time": "06:45",
            "timer_1_enabled": True,
        },
        7,
    )
    assert command.path == "/charging-profiles/7"
    assert command.setting == cmd.MULTI_SETTING
    body = command.body
    assert body["settings"]["targetStateOfChargeInPercent"] == 90
    assert body["settings"]["maxChargingCurrent"] == "MAXIMUM"
    assert body["preferredChargingTimes"][1]["startTime"] == "23:00"
    assert body["timers"][0] == {
        "id": 10,
        "enabled": True,
        "type": "RECURRING",
        "recurringOn": ["MONDAY", "FRIDAY"],
        "time": "06:45",
    }
    assert command.expected["timer_1_days"] == ["MONDAY", "FRIDAY"]
    # The values read back from the changed body match what is expected.
    assert {
        name: cmd.profile_values(body)[name] for name in command.expected
    } == command.expected

    one_off = cmd.profile_update(vehicle, {"timer_1_one_off_day": "tuesday"}, 7)
    assert one_off.body["timers"][0]["type"] == "ONE_OFF"
    assert one_off.body["timers"][0]["oneOffDay"] == "TUESDAY"
    assert "recurringOn" not in one_off.body["timers"][0]

    single = cmd.profile_update(vehicle, {"target_soc": 60})
    assert (single.key, single.setting, single.profile_id) == (
        "profile_target_soc",
        "target_soc",
        4,
    )
    for bad in (
        {},
        {"nonsense": 1},
        {"target_soc": 55},
        {"timer_1_time": "25:00"},
        {"timer_1_days": []},
        {"timer_1_one_off_day": "SOMEDAY"},
    ):
        with pytest.raises(cmd.CommandError) as err:
            cmd.profile_update(vehicle, bad, 7)
        assert err.value.reason == "invalid_value"
    with pytest.raises(cmd.CommandError) as err:
        cmd.profile_update(vehicle, {"timer_2_enabled": True}, 7)
    assert (err.value.reason, err.value.placeholders) == ("no_timer", {"timer": "2"})


def test_timer_values() -> None:
    """Timers read back: days only for RECURRING, a day only for ONE_OFF."""
    item = _work()
    item["timers"] = [
        {
            "id": 1,
            "enabled": True,
            "type": "RECURRING",
            "time": "07:00:00",
            "recurringOn": ["SUNDAY", "MONDAY"],
        },
        "broken",
    ]
    values = cmd.profile_values(item)
    assert values["timer_1_time"] == "07:00"
    assert values["timer_1_days"] == ["MONDAY", "SUNDAY"]
    assert values["timer_1_one_off_day"] is None
    assert values["timer_2_enabled"] is None


async def test_action_sends_one_put(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """One PUT of the saved profile; every changed entity shows pending."""
    await _setup(hass, aioclient_mock, config_entry, freezer)
    url = f"{VEHICLE_URL}/charging-profiles/7"
    aioclient_mock.put(url, status=202, headers=COMMAND_HEADERS)
    target = f"number.{CAR}_fiction_work_target_charge"
    await _act(
        hass,
        target,
        target_soc=60,
        reduced_current=False,
        preferred_charging_times=[{"number": 2, "enabled": False}],
        timers=[{"number": 1, "enabled": True, "time": "07:30", "days": ["monday"]}],
    )
    ((method, sent_url, body, _),) = aioclient_mock.mock_calls
    assert (method, str(sent_url)) == ("PUT", url)
    assert body["settings"]["targetStateOfChargeInPercent"] == 60
    assert body["timers"][0]["recurringOn"] == ["MONDAY"]
    assert hass.states.get(target).attributes["pending"] == 60
    assert (
        hass.states.get(f"switch.{CAR}_fiction_work_reduced_current").attributes[
            "pending"
        ]
        == "off"
    )
    assert (
        hass.states.get(f"switch.{CAR}_fiction_work_charging_time_2").attributes[
            "pending"
        ]
        == "off"
    )
    # Not changed: no hourglass; the location profile (4) is a different one.
    assert (
        hass.states.get(f"number.{CAR}_fiction_work_minimum_charge").attributes[
            "pending"
        ]
        is None
    )
    assert (
        hass.states.get(f"number.{CAR}_profile_target_charge").attributes["pending"]
        is None
    )

    # The next GET with all values confirms the whole command.
    changed = _work()
    changed["settings"]["targetStateOfChargeInPercent"] = 60
    changed["settings"]["maxChargingCurrent"] = "MAXIMUM"
    changed["preferredChargingTimes"][1]["enabled"] = False
    changed["timers"][0] = {
        "id": 10,
        "enabled": True,
        "type": "RECURRING",
        "recurringOn": ["MONDAY"],
        "time": "07:30",
    }
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        VEHICLE_URL,
        json={"vehicle": _vehicle(profile(4), changed)},
        headers=QUOTA_HEADERS,
    )
    freezer.tick(timedelta(minutes=5))
    coordinator = config_entry.runtime_data.coordinator
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator.pending_command(cmd.CommandGroup.PROFILE) is None
    assert coordinator.commands.results[cmd.CommandGroup.PROFILE].result == "confirmed"
    assert hass.states.get(target).state == "60"


async def test_action_on_location_entity(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A location control as target changes the profile of the current place."""
    await _setup(hass, aioclient_mock, config_entry, freezer)
    aioclient_mock.put(
        f"{VEHICLE_URL}/charging-profiles/4", status=202, headers=COMMAND_HEADERS
    )
    await _act(
        hass,
        [f"time.{CAR}_charging_time_1_from", f"switch.{CAR}_charging_time_1"],
        target_soc=70,
        min_soc=10,
    )
    assert len(aioclient_mock.mock_calls) == 1


@pytest.mark.parametrize(
    ("entity_ids", "data", "key"),
    [
        (
            [f"number.{CAR}_charge_limit"],
            {"target_soc": 80},
            "action_not_profile_entity",
        ),
        ([f"sensor.{CAR}_mileage"], {"target_soc": 80}, "action_not_profile_entity"),
        (["number.unknown"], {"target_soc": 80}, "action_not_profile_entity"),
        (
            [
                f"number.{CAR}_fiction_work_target_charge",
                f"number.{CAR}_fiction_home_target_charge",
            ],
            {"target_soc": 80},
            "action_one_profile",
        ),
        ([f"number.{CAR}_fiction_work_target_charge"], {}, "action_no_changes"),
        (
            [f"number.{CAR}_fiction_work_target_charge"],
            {"timers": [{"number": 5, "enabled": True}]},
            "command_no_timer",
        ),
    ],
)
async def test_action_refused(  # noqa: PLR0913, PLR0917
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    entity_ids: list[str],
    data: dict[str, Any],
    key: str,
) -> None:
    """Wrong targets or nothing to change: refused, nothing sent."""
    await _setup(hass, aioclient_mock, config_entry, freezer)
    with pytest.raises(ServiceValidationError) as err:
        await _act(hass, entity_ids, **data)
    assert err.value.translation_key == key
    assert aioclient_mock.mock_calls == []


async def test_action_entry_not_loaded(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The entities stay in the registry after an unload; the action refuses."""
    await _setup(hass, aioclient_mock, config_entry, freezer)
    await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as err:
        await _act(hass, f"number.{CAR}_fiction_work_target_charge", target_soc=80)
    assert err.value.translation_key == "action_not_loaded"
