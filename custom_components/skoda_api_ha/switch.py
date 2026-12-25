"""Switches: API access, charging, charging current and profile settings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory

from . import commands
from .commands import CommandGroup
from .const import CONF_API_ENABLED
from .entity import (
    SkodaControlDescription,
    SkodaControlEntity,
    SkodaEntity,
    SkodaEntityDescription,
    profile_value,
    supported_controls,
)
from .profiles import async_setup_profile_entities, profile_slots

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SkodaDataUpdateCoordinator
    from .data import SkodaConfigEntry

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SkodaSwitchDescription(SwitchEntityDescription, SkodaControlDescription):
    """Profile setting shown as a switch; ``on``/``off`` are the API values."""

    setting: str
    on: Any = True
    off: Any = False
    # Preferred charging time number (1-4), None for other settings.
    slot: int | None = None


def _description(
    key: str, setting: str, *, on: Any = True, off: Any = False, slot: int | None = None
) -> SkodaSwitchDescription:
    return SkodaSwitchDescription(
        key=key,
        translation_key=key,
        section="chargingProfiles",
        operation=commands.OP_PROFILE,
        group=CommandGroup.PROFILE,
        setting=setting,
        on=on,
        off=off,
        slot=slot,
    )


API_SWITCH = SkodaEntityDescription(
    key="api_access",
    translation_key="api_access",
    section="vehicle",
    entity_category=EntityCategory.CONFIG,
)

CHARGING_SWITCH = SkodaControlDescription(
    key="charging",
    translation_key="charging",
    section="charging",
    operation=commands.OP_START_CHARGING,
    group=CommandGroup.CHARGING,
)

CHARGING_CURRENT_SWITCH = SkodaControlDescription(
    key="reduced_charging_current",
    translation_key="reduced_charging_current",
    section="charging",
    operation=commands.OP_CHARGING_CURRENT,
    group=CommandGroup.CHARGING_CURRENT,
)

AUX_HEATING_SWITCH = SkodaControlDescription(
    key="aux_heating",
    translation_key="aux_heating",
    section="auxiliaryHeating",
    operation=commands.OP_START_AUX_HEATING,
    group=CommandGroup.AUX_HEATING,
)

ACTIVE_VENTILATION_SWITCH = SkodaControlDescription(
    key="active_ventilation",
    translation_key="active_ventilation",
    section="activeVentilation",
    operation=commands.OP_START_VENTILATION,
    group=CommandGroup.ACTIVE_VENTILATION,
)

SWITCHES: tuple[SkodaSwitchDescription, ...] = (
    _description("reduced_current", "max_current", on="REDUCED", off="MAXIMUM"),
    _description("auto_unlock_plug", "auto_unlock", on="PERMANENT", off="OFF"),
    *(
        _description(f"charging_time_{n}", f"time_{n}_enabled", slot=n)
        for n in range(1, commands.PROFILE_SLOTS + 1)
    ),
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the profile switches the vehicle supports."""
    coordinator = entry.runtime_data.coordinator
    entities: list[SwitchEntity] = [SkodaApiSwitch(coordinator, API_SWITCH)]
    entities.extend(
        SkodaChargingSwitch(coordinator, description)
        for description in supported_controls(coordinator, (CHARGING_SWITCH,))
    )
    entities.extend(
        SkodaAuxHeatingSwitch(coordinator, description)
        for description in supported_controls(coordinator, (AUX_HEATING_SWITCH,))
    )
    entities.extend(
        SkodaVentilationSwitch(coordinator, description)
        for description in supported_controls(coordinator, (ACTIVE_VENTILATION_SWITCH,))
    )
    if _reduced_current_supported(coordinator):
        entities.extend(
            SkodaChargingCurrentSwitch(coordinator, description)
            for description in supported_controls(
                coordinator, (CHARGING_CURRENT_SWITCH,)
            )
        )
    entities.extend(
        SkodaProfileSwitch(coordinator, description)
        for description in supported_controls(coordinator, SWITCHES)
    )
    async_add_entities(entities)

    def _profile_entities(profile: dict[str, Any]) -> list[SkodaProfileSwitch]:
        slots = profile_slots(profile)
        result = []
        for description in SWITCHES:
            slot = description.slot
            if slot is not None and slot > slots:
                continue
            entity = SkodaProfileSwitch(coordinator, description)
            # Preferred charging times of other profiles: off by default.
            entity.bind_profile(profile, enabled=slot is None)
            result.append(entity)
        return result

    async_setup_profile_entities(
        coordinator, entry, "switch", async_add_entities, _profile_entities
    )


def _reduced_current_supported(coordinator: SkodaDataUpdateCoordinator) -> bool:
    """``setChargingCurrent`` with MAXIMUM/REDUCED (not a limit in amperes).

    The parameter list is empty while the vehicle's charging settings cannot
    be read; then ``maxChargeCurrentAc`` in the charging settings decides.
    """
    if coordinator.data is None:
        return False
    vehicle = coordinator.data.vehicle
    params = commands.operation_parameters(vehicle, commands.OP_CHARGING_CURRENT)
    if params:
        return commands.PARAM_CHARGING_CURRENT in params
    return "maxChargeCurrentAc" in commands.charging_settings(vehicle)


class SkodaApiSwitch(SkodaEntity, SwitchEntity):
    """All API traffic of this vehicle on or off (0 requests to switch).

    Off: no regular GET, no refresh, no command, no confirmation GET. The
    sensors keep the last data; the controls become unavailable. On: the
    next regular GET follows the quota plan (no extra request).
    """

    entity_description: SkodaEntityDescription

    @property
    def available(self) -> bool:
        """Always usable; it does not depend on the API."""
        return True

    @property
    def is_on(self) -> bool:
        """Whether the integration talks to the API."""
        return self.coordinator.api_enabled

    def _set(self, enabled: bool) -> None:  # noqa: FBT001
        entry = self.coordinator.config_entry
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_API_ENABLED: enabled}
        )

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Allow API requests again."""
        self._set(True)  # noqa: FBT003

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Stop all API requests."""
        self._set(False)  # noqa: FBT003


class SkodaProfileSwitch(SkodaControlEntity, SwitchEntity):
    """State from the last GET; switching sends the whole location profile."""

    entity_description: SkodaSwitchDescription

    def __init__(
        self,
        coordinator: SkodaDataUpdateCoordinator,
        description: SkodaSwitchDescription,
    ) -> None:
        """Remember which profile setting a pending command must match."""
        super().__init__(coordinator, description)
        self._pending_setting = description.setting

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``pending``: on or off while a change of this setting waits."""
        expected = self._pending_for_me(CommandGroup.PROFILE)
        if expected is None:
            return {"pending": None}
        return {"pending": "on" if expected == self.entity_description.on else "off"}

    @property
    def is_on(self) -> bool | None:
        """On, off or unknown from the last GET."""
        value = profile_value(
            self.vehicle, self.entity_description.setting, self._profile_id
        )
        if value is None:
            return None
        return value == self.entity_description.on

    async def _async_set(self, value: Any) -> None:
        setting = self.entity_description.setting
        profile_id = self._profile_id
        await self.async_send(
            lambda v: commands.profile_setting(v, setting, value, profile_id)
        )

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Turn the setting on."""
        await self._async_set(self.entity_description.on)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn the setting off."""
        await self._async_set(self.entity_description.off)


class SkodaChargingSwitch(SkodaControlEntity, SwitchEntity):
    """Charging on or off in one control (START or STOP, one request).

    Unavailable while the cable is unplugged. While a command waits for
    confirmation the switch shows the requested state with an hourglass;
    a GET then decides (not confirmed: back to the vehicle's state).
    """

    @property
    def available(self) -> bool:
        """Only with the cable plugged in (unknown does not block)."""
        return (
            super().available
            and commands.cable_connected(self.vehicle or {}) is not False
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``pending``: on or off while a charging command waits."""
        pending = self.coordinator.pending_command(CommandGroup.CHARGING)
        if pending is None:
            return {"pending": None}
        return {"pending": "on" if pending.expected else "off"}

    @property
    def is_on(self) -> bool | None:
        """Requested state while a command waits, else charging from the GET."""
        pending = self.coordinator.pending_command(CommandGroup.CHARGING)
        if pending is not None:
            return bool(pending.expected)
        state = commands.charging_state(self.vehicle or {})
        if state == commands.CHARGING_STATE:
            return True
        if state in commands.STOPPED_STATES:
            return False
        return None

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Start charging."""
        await self.async_send(commands.charging_start)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Stop charging."""
        await self.async_send(commands.charging_stop)


class SkodaChargingCurrentSwitch(SkodaControlEntity, SwitchEntity):
    """Vehicle charging current: on = reduced, off = maximum (one PUT).

    ``setChargingCurrent`` (API 1.3.0) changes ``charging.settings
    .maxChargeCurrentAc``, the value used when charging starts. It does not
    change the charging profiles.
    """

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``pending``: on or off while a change waits for confirmation."""
        pending = self.coordinator.pending_command(CommandGroup.CHARGING_CURRENT)
        if pending is None:
            return {"pending": None}
        return {"pending": "on" if pending.expected == "REDUCED" else "off"}

    @property
    def is_on(self) -> bool | None:
        """On when the vehicle charges with reduced current (last GET)."""
        value = commands.charging_settings(self.vehicle or {}).get("maxChargeCurrentAc")
        if value not in commands.CURRENT_VALUES:
            return None
        return value == "REDUCED"

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Charge with reduced current."""
        await self.async_send(lambda v: commands.charging_current(v, "REDUCED"))

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Charge with maximum current."""
        await self.async_send(lambda v: commands.charging_current(v, "MAXIMUM"))


class SkodaAuxHeatingSwitch(SkodaControlEntity, SwitchEntity):
    """Auxiliary heating on or off (START with the S-PIN, or STOP).

    Only for vehicles that report ``auxiliaryHeating`` and list
    ``startAuxiliaryHeating``. START uses the vehicle's own temperature,
    mode and duration. While a command waits the switch shows the requested
    state with an hourglass; a GET then decides. Not tested on a real
    vehicle.
    """

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``pending`` plus the vehicle's settings of the last GET."""
        section = (self.vehicle or {}).get("auxiliaryHeating")
        section = section if isinstance(section, dict) else {}
        temperature = section.get("targetTemperature")
        pending = self.coordinator.pending_command(CommandGroup.AUX_HEATING)
        return {
            "pending": None
            if pending is None
            else ("on" if pending.expected else "off"),
            "start_mode": section.get("startMode"),
            "duration_s": section.get("durationInSeconds"),
            "target_temperature": temperature.get("value")
            if isinstance(temperature, dict)
            else None,
        }

    @property
    def is_on(self) -> bool | None:
        """Requested state while a command waits, else the state of the GET."""
        pending = self.coordinator.pending_command(CommandGroup.AUX_HEATING)
        if pending is not None:
            return bool(pending.expected)
        state = commands.aux_heating_state(self.vehicle or {})
        if state in commands.AUX_ACTIVE_STATES:
            return True
        if state in commands.AUX_OFF_STATES:
            return False
        return None

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Start the auxiliary heating (needs the S-PIN)."""
        await self.async_send(commands.aux_heating_start)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Stop the auxiliary heating."""
        await self.async_send(commands.aux_heating_stop)


class SkodaVentilationSwitch(SkodaControlEntity, SwitchEntity):
    """Active ventilation on or off (one POST without a body).

    Only for vehicles that report ``activeVentilation`` and list
    ``startActiveVentilation``. While a command waits the switch shows the
    requested state with an hourglass; a GET then decides. Not tested on a
    real vehicle.
    """

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``pending`` plus how long the ventilation runs once started."""
        section = (self.vehicle or {}).get("activeVentilation")
        section = section if isinstance(section, dict) else {}
        pending = self.coordinator.pending_command(CommandGroup.ACTIVE_VENTILATION)
        return {
            "pending": None
            if pending is None
            else ("on" if pending.expected else "off"),
            "duration_s": section.get("durationInSeconds"),
        }

    @property
    def is_on(self) -> bool | None:
        """Requested state while a command waits, else the state of the GET."""
        pending = self.coordinator.pending_command(CommandGroup.ACTIVE_VENTILATION)
        if pending is not None:
            return bool(pending.expected)
        state = commands.ventilation_state(self.vehicle or {})
        if state in commands.VENTILATION_ACTIVE_STATES:
            return True
        if state in commands.VENTILATION_OFF_STATES:
            return False
        return None

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Start the active ventilation."""
        await self.async_send(commands.ventilation_start)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Stop the active ventilation."""
        await self.async_send(commands.ventilation_stop)
