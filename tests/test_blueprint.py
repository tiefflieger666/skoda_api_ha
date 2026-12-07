"""The blueprint that changes a charging profile with safeguards."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from homeassistant.components.automation.config import (
    AUTOMATION_BLUEPRINT_SCHEMA,
    async_validate_config_item,
)
from homeassistant.components.blueprint import models
from homeassistant.helpers.template import Template
from homeassistant.util.yaml import load_yaml_dict

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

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
        }
        return template.async_render({**base, **values}, parse_result=True)

    assert render() == {}
    assert render(target_soc=80, reduced_current="on", min_soc=0) == {
        "target_soc": 80,
        "min_soc": 0,
        "reduced_current": True,
    }
    assert render(unlock_cable="off") == {"unlock_cable": False}
