"""Tiempo: se guarda en UTC (ISO con Z) y se interpreta en la zona horaria del usuario."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def now() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime | None = None) -> str:
    return (dt or now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def valid_zone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False


def local_to_utc(value: str, tz: str) -> str:
    """«2026-05-01T09:00» en la zona del usuario → UTC. Si ya trae desfase, se respeta."""
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as e:
        raise ValueError(f"Fecha no válida: {value!r}. Usa AAAA-MM-DDTHH:MM.") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=zone(tz))
    return iso(dt)


def human(value: str, tz: str) -> str:
    return parse(value).astimezone(zone(tz)).strftime("%Y-%m-%d %H:%M")


def advance(due: datetime, repeat: str, tz: str) -> datetime:
    """Siguiente repetición, conservando la hora local aunque cambie el horario de verano."""
    local = due.astimezone(zone(tz))
    days = {"daily": 1, "weekly": 7}.get(repeat)
    current = now()
    while True:
        if days:
            local = local + timedelta(days=days)
        elif repeat == "weekdays":
            local = local + timedelta(days=1)
            while local.weekday() >= 5:
                local = local + timedelta(days=1)
        elif repeat == "hourly":
            local = (local.astimezone(UTC) + timedelta(hours=1)).astimezone(zone(tz))
        else:
            raise ValueError(f"Repetición no soportada: {repeat}")
        if local.astimezone(UTC) > current:
            return local.astimezone(UTC)
