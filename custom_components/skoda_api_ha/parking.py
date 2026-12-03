"""Parking alert rules (no Home Assistant imports).

A vehicle that is parked (``parkingPosition.state`` PARKED) but not secured
starts an incident. After the user's delay the alert goes out once if the
latest GET still shows it; the incident ends when a GET shows the vehicle
secured or no longer parked. Only reported values count: a lock state
that is missing or UNKNOWN is reported as ``lock_unknown`` and never makes
the alert critical (user 2026-12-03).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

REASON_UNLOCKED = "unlocked"
REASON_DOORS = "doors_open"
REASON_TRUNK = "trunk_open"
REASON_BONNET = "bonnet_open"
REASON_WINDOWS = "windows_open"
REASON_SUNROOF = "sunroof_open"
REASON_LOCK_UNKNOWN = "lock_unknown"
REASONS: tuple[str, ...] = (
    REASON_UNLOCKED,
    REASON_DOORS,
    REASON_TRUNK,
    REASON_BONNET,
    REASON_WINDOWS,
    REASON_SUNROOF,
    REASON_LOCK_UNKNOWN,
)


def _get(vehicle: dict[str, Any], *keys: str) -> Any:
    value: Any = vehicle
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def is_parked(vehicle: dict[str, Any]) -> bool:
    """Whether the vehicle reports itself parked."""
    return _get(vehicle, "parkingPosition", "state") == "PARKED"


def unsecured_reasons(vehicle: dict[str, Any], *, check_windows: bool) -> list[str]:
    """Why a vehicle is not secured, in a fixed order (empty: secured)."""
    overall = _get(vehicle, "status", "overall")
    overall = overall if isinstance(overall, dict) else {}
    detail = _get(vehicle, "status", "detail")
    detail = detail if isinstance(detail, dict) else {}
    locked = overall.get("locked")
    doors_locked = overall.get("doorsLocked")
    reliable = overall.get("reliableLockStatus")
    reasons: list[str] = []
    if "NO" in (locked, doors_locked) or reliable == "UNLOCKED":
        reasons.append(REASON_UNLOCKED)
    if overall.get("doors") == "OPEN" or doors_locked == "OPENED":
        reasons.append(REASON_DOORS)
    if detail.get("trunk") == "OPEN" or doors_locked == "TRUNK_OPENED":
        reasons.append(REASON_TRUNK)
    if detail.get("bonnet") == "OPEN":
        reasons.append(REASON_BONNET)
    if check_windows:
        if overall.get("windows") == "OPEN":
            reasons.append(REASON_WINDOWS)
        if detail.get("sunroof") == "OPEN":
            reasons.append(REASON_SUNROOF)
    locked_proof = "YES" in (locked, doors_locked) or reliable == "LOCKED"
    if REASON_UNLOCKED not in reasons and not locked_proof:
        reasons.append(REASON_LOCK_UNKNOWN)
    return reasons


def is_critical(reasons: list[str]) -> bool:
    """Whether the reasons show a real problem (not only an unknown lock)."""
    return any(reason != REASON_LOCK_UNKNOWN for reason in reasons)


def captured_at(vehicle: dict[str, Any]) -> datetime | None:
    """When the vehicle captured its status (``status.carCapturedTimestamp``)."""
    value = _get(vehicle, "status", "carCapturedTimestamp")
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


@dataclass(frozen=True, slots=True)
class Incident:
    """One stretch of parked and unsecured. Kept in Store."""

    started_at: datetime
    alerted: bool = False

    def as_dict(self) -> dict[str, Any]:
        """JSON-safe form for ``Store``."""
        return {"started_at": self.started_at.isoformat(), "alerted": self.alerted}

    @classmethod
    def from_dict(cls, data: Any) -> Incident | None:
        """Read the stored form; anything invalid is dropped."""
        if not isinstance(data, dict) or not isinstance(data.get("started_at"), str):
            return None
        try:
            started = datetime.fromisoformat(data["started_at"])
        except ValueError:
            return None
        if started.tzinfo is None:
            return None
        return cls(started, alerted=data.get("alerted") is True)


@dataclass(frozen=True, slots=True)
class Step:
    """Outcome of one evaluation."""

    incident: Incident | None
    reasons: list[str]
    # Send the alert now.
    alert: bool = False
    # Evaluate again at this time (the delay of an open incident ends).
    recheck_at: datetime | None = None


def evaluate(  # noqa: PLR0913 - all inputs of the rule
    incident: Incident | None,
    vehicle: dict[str, Any],
    now: datetime,
    *,
    delay: timedelta,
    interval: timedelta,
    check_windows: bool,
) -> Step:
    """Advance the incident with the latest GET (fresh data only)."""
    if not is_parked(vehicle):
        return Step(None, [])
    reasons = unsecured_reasons(vehicle, check_windows=check_windows)
    if not reasons:
        return Step(None, [])
    if incident is None:
        captured = captured_at(vehicle)
        start = captured if captured is not None and now - captured <= interval else now
        incident = Incident(min(start, now))
    if incident.alerted:
        return Step(incident, reasons)
    due = incident.started_at + delay
    if now >= due:
        return Step(replace(incident, alerted=True), reasons, alert=True)
    return Step(incident, reasons, recheck_at=due)
