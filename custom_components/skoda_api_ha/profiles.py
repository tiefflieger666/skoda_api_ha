"""Entities for every saved charging profile (not only the current location).

The location entities (``profile_*``, ``charging_time_*``, ...) follow the
profile of the place where the vehicle is. In addition every saved profile
gets its own entities, named after the profile, so a profile can be changed
while the vehicle is somewhere else. They cost no request: they read the
regular GET; a change is one PUT of that whole profile.

* New profiles get their entities after the GET that first reports them.
* A profile missing from ``MISSING_GETS_TO_REMOVE`` successful GETs in a row
  (that report other profiles) loses its entities; until then they are
  unavailable. A missing list (``CHARGING_PROFILES_UNAVAILABLE``) or an empty
  one changes nothing: the API sometimes sends an empty list for a while
  although the profiles still exist, so it does not prove a deletion.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from . import commands
from .const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from datetime import datetime

    from homeassistant.helpers.entity import Entity
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SkodaDataUpdateCoordinator
    from .data import SkodaConfigEntry

MISSING_GETS_TO_REMOVE = 2

type Profile = dict[str, Any]


def profile_unique_prefix(vin: str, profile_id: int) -> str:
    """Start of the unique IDs of the entities of one saved profile."""
    return f"{vin}_profile_{profile_id}_"


def profile_slots(profile: Profile) -> int:
    """Return how many preferred charging times the profile has (at most 4)."""
    times = profile.get("preferredChargingTimes")
    if not isinstance(times, list):
        return 0
    return min(len(times), commands.PROFILE_SLOTS)


class ProfileTracker:
    """Which profiles have entities, per platform; shared by all platforms."""

    def __init__(self) -> None:
        """Start without profiles."""
        self.added: dict[str, set[int]] = {}
        self.missing: dict[int, int] = {}
        self._last_success: datetime | None = None

    def known(self) -> set[int]:
        """Profile ids with entities on any platform."""
        return set().union(*self.added.values()) if self.added else set()

    def forget(self, profile_id: int) -> None:
        """Forget a removed profile, so it is added again if it comes back."""
        for ids in self.added.values():
            ids.discard(profile_id)
        self.missing.pop(profile_id, None)

    def gone(self, vehicle: dict[str, Any], success_at: datetime | None) -> list[int]:
        """Profiles to remove after this GET (counted once per successful GET)."""
        if success_at is None or success_at == self._last_success:
            return []
        self._last_success = success_at
        section = vehicle.get("chargingProfiles")
        if not isinstance(section, dict) or not isinstance(
            section.get("profiles"), list
        ):
            return []
        present = {profile["id"] for profile in commands.profiles(vehicle)}
        if not present:
            return []
        gone: list[int] = []
        for profile_id in self.known():
            if profile_id in present:
                self.missing.pop(profile_id, None)
                continue
            self.missing[profile_id] = self.missing.get(profile_id, 0) + 1
            if self.missing[profile_id] >= MISSING_GETS_TO_REMOVE:
                gone.append(profile_id)
        return gone


def profiles_supported(coordinator: SkodaDataUpdateCoordinator) -> bool:
    """Whether the vehicle lists ``updateChargingProfile`` (or no operations)."""
    data = coordinator.data
    if data is None:
        return False
    operations = data.vehicle.get("operations")
    if not isinstance(operations, list):
        return True
    return commands.OP_PROFILE in commands.operation_names(data.vehicle)


def async_setup_profile_entities(
    coordinator: SkodaDataUpdateCoordinator,
    entry: SkodaConfigEntry,
    platform: str,
    async_add_entities: AddConfigEntryEntitiesCallback,
    factory: Callable[[Profile], Iterable[Entity]],
) -> None:
    """Add the entities of each saved profile now and when new ones appear."""
    added = coordinator.profile_tracker.added.setdefault(platform, set())

    @callback
    def _add() -> None:
        if not profiles_supported(coordinator) or coordinator.data is None:
            return
        new: list[Entity] = []
        for profile in commands.profiles(coordinator.data.vehicle):
            if profile["id"] in added:
                continue
            added.add(profile["id"])
            new.extend(factory(profile))
        if new:
            async_add_entities(new)

    _add()
    entry.async_on_unload(coordinator.async_add_listener(_add))


def async_setup_profile_cleanup(hass: HomeAssistant, entry: SkodaConfigEntry) -> None:
    """Remove the entities of profiles that the vehicle no longer reports."""
    coordinator = entry.runtime_data.coordinator
    tracker = coordinator.profile_tracker

    @callback
    def _check() -> None:
        data = coordinator.data
        if data is None or not profiles_supported(coordinator):
            return
        gone = tracker.gone(data.vehicle, coordinator.last_success_at)
        if not gone:
            return
        registry = er.async_get(hass)
        for profile_id in gone:
            prefix = profile_unique_prefix(coordinator.vin, profile_id)
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
                if entity.platform == DOMAIN and entity.unique_id.startswith(prefix):
                    registry.async_remove(entity.entity_id)
            tracker.forget(profile_id)

    entry.async_on_unload(coordinator.async_add_listener(_check))
