"""Parking alert: notify when the vehicle is parked but not secured.

Rules in ``parking.py``. This part reads the options, keeps the open
incident in its own ``Store`` (a restart does not alert again), waits for
the delay and sends the notifications. It only reads the regular GETs and
makes no request to the Škoda API (user 2026-12-03).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.zone import async_active_zone
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from . import parking
from .const import (
    CONF_ALERT_CRITICAL,
    CONF_ALERT_DELAY,
    CONF_ALERT_SAFE_ZONES,
    CONF_ALERT_TARGETS,
    CONF_ALERT_WINDOWS,
    DEFAULT_ALERT_CRITICAL,
    DEFAULT_ALERT_DELAY,
    DEFAULT_ALERT_WINDOWS,
    DOMAIN,
    LOGGER,
)
from .quota import interval_seconds

if TYPE_CHECKING:
    from .coordinator import SkodaDataUpdateCoordinator
    from .data import SkodaConfigEntry

STORAGE_VERSION = 1
MOBILE_APP_PREFIX = "notify.mobile_app_"
# Critical push of the Companion app: iOS plays it in silent mode and Focus,
# Android uses the alarm stream.
CRITICAL_DATA: dict[str, Any] = {
    "push": {"sound": {"name": "default", "critical": 1, "volume": 1.0}},
    "ttl": 0,
    "priority": "high",
    "channel": "alarm_stream",
}


def parking_storage_key(entry_id: str) -> str:
    """Store key of the open parking incident of one entry."""
    return f"{DOMAIN}.{entry_id}.parking"


def alert_options(options: dict[str, Any]) -> dict[str, Any]:
    """Return the parking alert options with their defaults."""
    targets = options.get(CONF_ALERT_TARGETS) or []
    zones = options.get(CONF_ALERT_SAFE_ZONES) or []
    return {
        CONF_ALERT_TARGETS: [t for t in targets if isinstance(t, str)],
        CONF_ALERT_DELAY: int(options.get(CONF_ALERT_DELAY, DEFAULT_ALERT_DELAY)),
        CONF_ALERT_WINDOWS: bool(
            options.get(CONF_ALERT_WINDOWS, DEFAULT_ALERT_WINDOWS)
        ),
        CONF_ALERT_CRITICAL: bool(
            options.get(CONF_ALERT_CRITICAL, DEFAULT_ALERT_CRITICAL)
        ),
        CONF_ALERT_SAFE_ZONES: [z for z in zones if isinstance(z, str)],
    }


class ParkingAlert:
    """The parking alert of one vehicle."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SkodaConfigEntry,
        coordinator: SkodaDataUpdateCoordinator,
    ) -> None:
        """Bind to the vehicle; nothing runs before ``async_start``."""
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, parking_storage_key(entry.entry_id), private=True
        )
        self.incident: parking.Incident | None = None
        # Data from before a restart never alerts: only GETs made since.
        self._seen_success: datetime | None = None
        self._fresh = False
        self._unsub_recheck: CALLBACK_TYPE | None = None

    async def async_start(self) -> None:
        """Restore the open incident and follow the GETs."""
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            self.incident = parking.Incident.from_dict(stored.get("incident"))
        self._seen_success = self.coordinator.last_success_at
        self.entry.async_on_unload(self.coordinator.async_add_listener(self._updated))
        self.entry.async_on_unload(self._cancel_recheck)

    @property
    def enabled(self) -> bool:
        """Whether at least one notify target is chosen."""
        return bool(alert_options(dict(self.entry.options))[CONF_ALERT_TARGETS])

    @callback
    def _updated(self) -> None:
        """Evaluate once per new successful GET."""
        success = self.coordinator.last_success_at
        if success is None or success == self._seen_success:
            return
        self._seen_success = success
        self._fresh = True
        self._evaluate()

    @callback
    def async_options_updated(self) -> None:
        """Decide again on the latest fresh GET (new delay or targets)."""
        if self._fresh:
            self._evaluate()

    @callback
    def _evaluate(self) -> None:
        self._cancel_recheck()
        data = self.coordinator.data
        if data is None:
            return
        options = alert_options(dict(self.entry.options))
        if not options[CONF_ALERT_TARGETS]:
            self._set_incident(None)
            return
        now = dt_util.utcnow()
        step = parking.evaluate(
            self.incident,
            data.vehicle,
            now,
            delay=timedelta(minutes=options[CONF_ALERT_DELAY]),
            interval=timedelta(
                seconds=interval_seconds(self.coordinator.polls_per_hour)
            ),
            check_windows=options[CONF_ALERT_WINDOWS],
        )
        self._set_incident(step.incident)
        if step.alert:
            self.entry.async_create_background_task(
                self.hass,
                self._async_send(data.vehicle, step.reasons, options),
                "skoda_api_ha_parking_alert",
            )
        elif step.recheck_at is not None:
            self._unsub_recheck = async_track_point_in_utc_time(
                self.hass, self._recheck, step.recheck_at
            )

    @callback
    def _recheck(self, _now: datetime) -> None:
        self._unsub_recheck = None
        self._evaluate()

    @callback
    def _cancel_recheck(self) -> None:
        if self._unsub_recheck is not None:
            self._unsub_recheck()
            self._unsub_recheck = None

    @callback
    def _set_incident(self, incident: parking.Incident | None) -> None:
        if incident == self.incident:
            return
        self.incident = incident
        self._store.async_delay_save(
            lambda: {"incident": incident.as_dict() if incident else None}, 1
        )

    def _place(self, vehicle: dict[str, Any]) -> tuple[str | None, str | None, str]:
        """Zone name, zone entity_id and address of the parking position."""
        position = vehicle.get("parkingPosition")
        position = position if isinstance(position, dict) else {}
        address = position.get("formattedAddress")
        address = address if isinstance(address, str) else ""
        gps = position.get("gpsCoordinates")
        gps = gps if isinstance(gps, dict) else {}
        lat, lon = gps.get("latitude"), gps.get("longitude")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            return None, None, address
        zone = async_active_zone(self.hass, lat, lon)
        if zone is None:
            return None, None, address
        return zone.name, zone.entity_id, address

    async def _async_send(
        self, vehicle: dict[str, Any], reasons: list[str], options: dict[str, Any]
    ) -> None:
        zone_name, zone_id, address = self._place(vehicle)
        safe = zone_id is not None and zone_id in options[CONF_ALERT_SAFE_ZONES]
        critical = (
            options[CONF_ALERT_CRITICAL] and parking.is_critical(reasons) and not safe
        )
        title, message = await self._async_texts(vehicle, reasons, zone_name, address)
        calls = []
        for target in options[CONF_ALERT_TARGETS]:
            domain, _, service = target.partition(".")
            if domain != "notify" or not service:
                LOGGER.warning("Parking alert: %s is not a notify action", target)
                continue
            payload: dict[str, Any] = {"title": title, "message": message}
            if critical and target.startswith(MOBILE_APP_PREFIX):
                payload["data"] = CRITICAL_DATA
            calls.append(
                self.hass.services.async_call("notify", service, payload, blocking=True)
            )
        results = await asyncio.gather(*calls, return_exceptions=True)
        for target, result in zip(options[CONF_ALERT_TARGETS], results, strict=False):
            if isinstance(result, Exception):
                LOGGER.warning("Parking alert to %s failed: %s", target, result)
        LOGGER.info(
            "Parking alert sent (%s, critical=%s, safe zone=%s)",
            ", ".join(reasons),
            critical,
            safe,
        )

    async def _async_texts(
        self,
        vehicle: dict[str, Any],
        reasons: list[str],
        zone_name: str | None,
        address: str,
    ) -> tuple[str, str]:
        """Title and message in the language of Home Assistant."""
        texts = await async_get_translations(
            self.hass, self.hass.config.language, "exceptions", [DOMAIN]
        )

        def text(key: str, **values: str) -> str:
            raw = texts.get(f"component.{DOMAIN}.exceptions.{key}.message", key)
            return raw.format(**values) if values else raw

        name = self.entry.title
        if zone_name and address:
            place = text("parking_place_zone_address", zone=zone_name, address=address)
        elif zone_name:
            place = text("parking_place_zone", zone=zone_name)
        elif address:
            place = text("parking_place_address", address=address)
        else:
            place = ""
        captured = parking.captured_at(vehicle)
        report = dt_util.as_local(captured).strftime("%H:%M") if captured else "?"
        if parking.is_critical(reasons):
            listed = ", ".join(
                text(f"parking_reason_{reason}")
                for reason in reasons
                if reason != parking.REASON_LOCK_UNKNOWN
            )
            message = text(
                "parking_message", name=name, place=place, reasons=listed, time=report
            )
        else:
            message = text(
                "parking_message_unknown", name=name, place=place, time=report
            )
        message = " ".join(message.split()).replace(" :", ":").replace(" .", ".")
        return text("parking_title", name=name), message
