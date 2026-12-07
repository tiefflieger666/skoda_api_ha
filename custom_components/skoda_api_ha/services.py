"""Action ``update_charging_profile``: several profile settings in one request.

The entities change one setting per request, and a second change of the
same profile waits until a GET shows the first. The action changes any
number of settings of one profile (incl. preferred charging times and
timers) with one PUT of the whole profile, built from the last GET.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from . import commands
from .const import DOMAIN

if TYPE_CHECKING:
    from .coordinator import SkodaDataUpdateCoordinator

SERVICE_UPDATE_CHARGING_PROFILE = "update_charging_profile"

ATTR_TARGET_SOC = "target_soc"
ATTR_MIN_SOC = "min_soc"
ATTR_REDUCED_CURRENT = "reduced_current"
ATTR_UNLOCK_CABLE = "unlock_cable"
ATTR_PREFERRED_TIMES = "preferred_charging_times"
ATTR_TIMERS = "timers"

_DAY = vol.All(cv.string, vol.Upper, vol.In(commands.WEEKDAYS))
_TIME = vol.All(cv.string, vol.Match(r"^\d{2}:\d{2}(:\d{2})?$"))

_PREFERRED_TIME = vol.Schema(
    {
        vol.Required("number"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=commands.PROFILE_SLOTS)
        ),
        vol.Optional("enabled"): cv.boolean,
        vol.Inclusive("start", "window"): _TIME,
        vol.Inclusive("end", "window"): _TIME,
    }
)

_TIMER = vol.Schema(
    {
        vol.Required("number"): vol.All(vol.Coerce(int), vol.Range(min=1, max=99)),
        vol.Optional("enabled"): cv.boolean,
        vol.Optional("time"): _TIME,
        vol.Exclusive("days", "kind"): vol.All(
            cv.ensure_list, [_DAY], vol.Length(min=1)
        ),
        vol.Exclusive("one_off_day", "kind"): _DAY,
    }
)

SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_TARGET_SOC): vol.Coerce(int),
        vol.Optional(ATTR_MIN_SOC): vol.Coerce(int),
        vol.Optional(ATTR_REDUCED_CURRENT): cv.boolean,
        vol.Optional(ATTR_UNLOCK_CABLE): cv.boolean,
        vol.Optional(ATTR_PREFERRED_TIMES): vol.All(cv.ensure_list, [_PREFERRED_TIME]),
        vol.Optional(ATTR_TIMERS): vol.All(cv.ensure_list, [_TIMER]),
    }
)

# Unique ID of an entity of a saved profile: <VIN>_profile_<id>_<key>.
_SAVED_PROFILE_RE = re.compile(r"^[A-Z0-9]+_profile_(\d+)_")
_PROFILE_DOMAINS = frozenset({"number", "switch", "time"})


def _hhmm(value: str) -> str:
    return value[:5]


def changes_from_call(data: dict[str, Any]) -> dict[str, Any]:
    """Map the action fields to profile settings (``commands.profile_values``)."""
    changes: dict[str, Any] = {}
    if ATTR_TARGET_SOC in data:
        changes["target_soc"] = data[ATTR_TARGET_SOC]
    if ATTR_MIN_SOC in data:
        changes["min_soc"] = data[ATTR_MIN_SOC]
    if ATTR_REDUCED_CURRENT in data:
        changes["max_current"] = "REDUCED" if data[ATTR_REDUCED_CURRENT] else "MAXIMUM"
    if ATTR_UNLOCK_CABLE in data:
        changes["auto_unlock"] = "PERMANENT" if data[ATTR_UNLOCK_CABLE] else "OFF"
    for item in data.get(ATTR_PREFERRED_TIMES, []):
        n = item["number"]
        if "enabled" in item:
            changes[f"time_{n}_enabled"] = item["enabled"]
        if "start" in item:
            changes[f"time_{n}"] = f"{_hhmm(item['start'])}-{_hhmm(item['end'])}"
    for item in data.get(ATTR_TIMERS, []):
        n = item["number"]
        if "enabled" in item:
            changes[f"timer_{n}_enabled"] = item["enabled"]
        if "time" in item:
            changes[f"timer_{n}_time"] = _hhmm(item["time"])
        if "days" in item:
            changes[f"timer_{n}_days"] = item["days"]
        if "one_off_day" in item:
            changes[f"timer_{n}_one_off_day"] = item["one_off_day"]
    return changes


def _error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def _resolve_target(
    hass: HomeAssistant, entity_ids: list[str]
) -> tuple[SkodaDataUpdateCoordinator, int | None]:
    """Return the vehicle and profile of the target entities (one profile)."""
    registry = er.async_get(hass)
    targets: set[tuple[str, int | None]] = set()
    for entity_id in entity_ids:
        entry = registry.async_get(entity_id)
        if (
            entry is None
            or entry.platform != DOMAIN
            or entry.domain not in _PROFILE_DOMAINS
            or entry.config_entry_id is None
        ):
            raise _error("action_not_profile_entity", entity_id=entity_id)
        match = _SAVED_PROFILE_RE.match(entry.unique_id)
        if match is None and not _is_location_entity(entry.unique_id):
            raise _error("action_not_profile_entity", entity_id=entity_id)
        targets.add((entry.config_entry_id, int(match.group(1)) if match else None))
    if len(targets) != 1:
        raise _error("action_one_profile")
    ((entry_id, profile_id),) = targets
    config_entry = hass.config_entries.async_get_entry(entry_id)
    if config_entry is None or config_entry.state is not ConfigEntryState.LOADED:
        raise _error("action_not_loaded")
    return config_entry.runtime_data.coordinator, profile_id


def _is_location_entity(unique_id: str) -> bool:
    """Entities of the location profile (no profile id in the unique ID)."""
    _, _, key = unique_id.partition("_")
    return key in LOCATION_KEYS


LOCATION_KEYS = frozenset(
    {
        "profile_target_soc",
        "profile_min_soc",
        "reduced_current",
        "auto_unlock_plug",
        *(f"charging_time_{n}" for n in range(1, commands.PROFILE_SLOTS + 1)),
        *(
            f"charging_time_{n}_{end}"
            for n in range(1, commands.PROFILE_SLOTS + 1)
            for end in ("start", "end")
        ),
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the action (once, in ``async_setup``)."""

    async def _update_charging_profile(call: ServiceCall) -> None:
        changes = changes_from_call(call.data)
        if not changes:
            raise _error("action_no_changes")
        coordinator, profile_id = _resolve_target(hass, call.data[ATTR_ENTITY_ID])
        await coordinator.async_send_command(
            lambda vehicle: commands.profile_update(vehicle, changes, profile_id)
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_CHARGING_PROFILE,
        _update_charging_profile,
        schema=SCHEMA,
    )
