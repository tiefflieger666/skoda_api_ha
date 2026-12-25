"""The blueprint that changes a charging profile with safeguards."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

from homeassistant.components.automation.config import (
    AUTOMATION_BLUEPRINT_SCHEMA,
    async_validate_config_item,
)
from homeassistant.components.blueprint import models
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.skoda_api_ha.services import SCHEMA, changes_from_call

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall

BLUEPRINT = (
    Path(__file__).parent.parent
    / "blueprints"
    / "automation"
    / "skoda_api_ha"
    / "update_charging_profile.yaml"
)
PROFILE = "number.fiction_car_fiction_home_target_charge"


def _load() -> models.Blueprint:
    return models.Blueprint(
        load_yaml_dict(BLUEPRINT),
        expected_domain="automation",
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )


def _inputs(**values: object) -> dict[str, object]:
    return {
        "when": [{"trigger": "time", "at": "21:00:00"}],
        "profile": PROFILE,
        "quota_sensor": "sensor.fiction_car_quota_remaining",
        **values,
    }


async def test_blueprint_is_valid(hass: HomeAssistant) -> None:
    """The blueprint loads and gives a valid automation."""
    blueprint = _load()
    inputs = models.BlueprintInputs(
        blueprint, {"use_blueprint": {"path": "x", "input": _inputs(target_soc=80)}}
    )
    config = inputs.async_substitute()
    validated = await async_validate_config_item(hass, "test", config)
    assert validated is not None
    assert validated.validation_status == "ok"


async def test_blueprint_changes(hass: HomeAssistant) -> None:
    """Only the fields that are not "do not change" go into the action."""
    blueprint = _load()
    variables = blueprint.data["variables"]
    template = Template(variables["changes"], hass)

    def render(**values: object) -> dict[str, object]:
        base = {
            "target_soc": 0,
            "min_soc": -1,
            "reduced_current": "keep",
            "unlock_cable": "keep",
            "preferred_times": [],
            "departure_timers": [],
        }
        return template.async_render({**base, **values}, parse_result=True)

    assert render() == {}
    assert render(target_soc=80, reduced_current="on", min_soc=0) == {
        "target_soc": 80,
        "min_soc": 0,
        "reduced_current": True,
    }
    assert render(unlock_cable="off") == {"unlock_cable": False}


async def _run(hass: HomeAssistant, **values: object) -> list[ServiceCall]:
    """Set up an automation from the blueprint, fire it and return the calls."""
    calls = async_mock_service(
        hass, "skoda_api_ha", "update_charging_profile", schema=SCHEMA
    )
    hass.states.async_set(PROFILE, "80")
    hass.states.async_set("sensor.fiction_car_quota_remaining", "20")
    config = models.BlueprintInputs(
        _load(),
        {
            "use_blueprint": {
                "path": "x",
                "input": _inputs(
                    when=[{"trigger": "event", "event_type": "go"}], **values
                ),
            }
        },
    ).async_substitute()
    assert await async_setup_component(
        hass, "automation", {"automation": [{"id": "x", "alias": "x", **config}]}
    )
    hass.bus.async_fire("go")
    # The automation stays in its pause (delay) after the action.
    for _ in range(10):
        await asyncio.sleep(0)
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "automation.x"}, blocking=True
    )
    await hass.async_block_till_done()
    return calls


async def test_blueprint_times_and_departures(hass: HomeAssistant) -> None:
    """Charging times and departures reach the action; untouched ones do not."""
    (call,) = await _run(
        hass,
        target_soc=80,
        time_1_state="on",
        time_1_start="22:00:00",
        time_1_end="06:00:00",
        time_3_state="off",
        timer_1_state="on",
        timer_1_time="07:30:00",
        timer_1_days=["monday", "friday"],
        timer_2_state="off",
    )
    assert changes_from_call(call.data) == {
        "target_soc": 80,
        "time_1_enabled": True,
        "time_1": "22:00-06:00",
        "time_3_enabled": False,
        "timer_1_enabled": True,
        "timer_1_time": "07:30",
        "timer_1_days": ["MONDAY", "FRIDAY"],
        "timer_2_enabled": False,
    }


async def test_blueprint_old_inputs_only(hass: HomeAssistant) -> None:
    """An automation made before the new fields sends the same as before."""
    (call,) = await _run(hass, min_soc=20)
    assert call.data == {"entity_id": [PROFILE], "min_soc": 20}


async def test_blueprint_nothing_to_change(hass: HomeAssistant) -> None:
    """All fields at their default: no request."""
    assert await _run(hass) == []


async def test_blueprint_half_window_is_refused(hass: HomeAssistant) -> None:
    """Only "from" without "to" is an error, not silently ignored."""
    assert await _run(hass, time_2_start="22:00:00") == []
    trace = hass.states.get("automation.x")
    assert trace is not None
    assert trace.attributes["last_triggered"] is not None
