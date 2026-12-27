"""El tiempo, con Open-Meteo: gratis y sin clave para uso personal. Solo recibe el nombre de la ciudad y sus coordenadas."""

import json
import math
import re
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

from booths import clock
from booths.core.intent import plain
from booths.db import Row
from booths.net import FetchError, fetch

PLACES = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
SOURCE = "Open-Meteo.com (CC BY 4.0)"
DAYS = 7
FRESH = timedelta(minutes=15)
LIKELY = 40  # % a partir del que una hora cuenta como «puede llover»
# Códigos de la OMM que usa Open-Meteo.
SKY = {
    0: "despejado", 1: "casi despejado", 2: "medio nublado", 3: "nublado", 45: "niebla", 48: "niebla helada",
    51: "llovizna ligera", 53: "llovizna", 55: "llovizna fuerte", 56: "llovizna helada", 57: "llovizna helada fuerte",
    61: "lluvia ligera", 63: "lluvia", 65: "lluvia fuerte", 66: "lluvia helada", 67: "lluvia helada fuerte",
    71: "nieve ligera", 73: "nieve", 75: "nieve fuerte", 77: "granos de nieve", 80: "chubascos ligeros", 81: "chubascos",
    82: "chubascos muy fuertes", 85: "chubascos de nieve", 86: "chubascos fuertes de nieve", 95: "tormenta",
    96: "tormenta con granizo", 99: "tormenta con granizo fuerte",
}  # fmt: skip
NOW = (
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "precipitation",
    "weather_code",
    "wind_speed_10m",
)
DAILY = (
    "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "precipitation_sum",
    "wind_speed_10m_max",
)  # fmt: skip
# Como se dicen y como se llaman de verdad: con el nombre corto el buscador devuelve un pueblo con ese nombre.
NICKNAMES = {
    "cdmx": "Ciudad de México", "df": "Ciudad de México", "mexico": "Ciudad de México", "juarez": "Ciudad Juárez",
    "slp": "San Luis Potosí", "durango": "Victoria de Durango", "queretaro": "Santiago de Querétaro",
    "victoria": "Ciudad Victoria", "tuxtla gutierrez": "Tuxtla Gtz", "tuxtla": "Tuxtla Gtz", "matamoros": "Heroica Matamoros",
}  # fmt: skip
MEXICO = {f"America/{c}" for c in (
    "Mexico_City", "Monterrey", "Merida", "Cancun", "Chihuahua", "Ciudad_Juarez", "Hermosillo", "Mazatlan", "Tijuana",
    "Matamoros", "Ojinaga", "Bahia_Banderas")}  # fmt: skip
HOME = re.compile(r"\bviv[oe] en ([^.,;:\n]{2,60})", re.I)


class WeatherError(Exception):
    pass


def home(profile: str) -> str:
    """La ciudad que el propio usuario escribió en su perfil («Vivo en…»)."""
    m = HOME.search(profile)
    return m[1].strip() if m else ""


def _clean(name: Any) -> str:
    """De fuera solo entran nombres de lugar: letras y poco más."""
    text = re.sub(r"[^\w .'’()-]", "", str(name or ""))[:60].strip()
    return re.sub(r"^(Estado|Comunidad Autónoma|Provincia|Departamento) del? ", "", text)


def _round(value: Any) -> int | None:
    return round(value) if isinstance(value, int | float) else None


class Weather:
    def __init__(self) -> None:
        self.fetcher = fetch
        self._seen: dict[str, tuple[Any, Any]] = {}

    async def _json(self, url: str, **params: Any) -> Row:
        address = f"{url}?{urlencode(params)}"
        seen = self._seen.get(address)
        if seen and clock.now() - seen[0] < FRESH:
            return dict(seen[1])
        try:
            data = json.loads((await self.fetcher(address)).data)
        except FetchError as e:
            raise WeatherError(f"No pude consultar el tiempo. {e}") from e
        except ValueError as e:
            raise WeatherError("El servicio del tiempo contestó algo que no se entiende.") from e
        if not isinstance(data, dict):
            raise WeatherError("El servicio del tiempo contestó algo que no se entiende.")
        if len(self._seen) > 50:
            self._seen.clear()
        self._seen[address] = (clock.now(), data)
        return data

    async def _find(self, place: str, timezone: str) -> Row:
        name, _, rest = place.partition(",")
        name = NICKNAMES.get(plain(name).strip(" ."), name) if timezone in MEXICO else name
        data = await self._json(PLACES, name=name.strip(), count=100, language="es", format="json")
        rows = [r for r in data.get("results") or [] if isinstance(r, dict) and "latitude" in r and "longitude" in r]
        if not rows:
            raise WeatherError(f"No encuentro «{place}». Prueba con el nombre de la ciudad y su estado o país.")
        hints = [plain(h).strip() for h in rest.split(",") if h.strip()]
        area, mexican = timezone.partition("/")[0], timezone in MEXICO

        def fit(r: Row) -> tuple[int, float]:
            """Primero lo que aclaró el usuario; luego la más grande, con ventaja para su país y su continente."""
            where = plain(f"{r.get('admin1', '')} {r.get('country', '')}")
            size = math.log10((r.get("population") or 0) + 10)
            size += 1.0 * (str(r.get("timezone", "")).partition("/")[0] == area)
            size += 1.5 * (mexican and r.get("country_code") == "MX")
            return sum(h in where for h in hints), size

        return max(rows, key=fit)

    async def forecast(self, place: str, timezone: str, day: date | None = None) -> Row:
        spot = await self._find(place, timezone)
        data = await self._json(
            FORECAST, latitude=spot["latitude"], longitude=spot["longitude"], current=",".join(NOW), daily=",".join(DAILY),
            hourly="precipitation_probability", timezone="auto", forecast_days=DAYS,
        )  # fmt: skip
        try:
            now, daily, hourly = data["current"], data["daily"], data["hourly"]
            today = str(now["time"])[:10]
            days = [
                {"date": when, "sky": SKY.get(sky, "sin dato"), "max_c": _round(top), "min_c": _round(low),
                 "rain_chance": chance, "rain_mm": rain, "wind_kmh": _round(wind)}
                for when, sky, top, low, chance, rain, wind in zip(daily["time"], *(daily[k] for k in DAILY), strict=True)
            ]  # fmt: skip
            hours = list(zip(hourly["time"], hourly["precipitation_probability"], strict=True))
        except (KeyError, TypeError, ValueError) as e:
            raise WeatherError("El servicio del tiempo cambió su formato: no puedo leerlo.") from e
        wanted = day.isoformat() if day else today
        if wanted not in {d["date"] for d in days}:
            raise WeatherError(f"Solo hay pronóstico de {days[0]['date']} a {days[-1]['date']}.")
        wet = [
            h[11:16]
            for h, chance in hours
            if h[:10] == wanted and h >= str(now["time"])[:13] and (chance or 0) >= LIKELY
        ]
        out: Row = {
            "place": ", ".join(dict.fromkeys(filter(None, (_clean(spot.get(k)) for k in ("name", "admin1", "country"))))),
            "days": [d for d in days if not day or d["date"] == wanted],
            "likely_rain_hours": wet, "source": SOURCE,
        }  # fmt: skip
        if wanted == today:
            out["now"] = {
                "time": str(now["time"])[11:16], "temp_c": _round(now["temperature_2m"]),
                "feels_c": _round(now["apparent_temperature"]), "humidity": now["relative_humidity_2m"],
                "sky": SKY.get(now["weather_code"], "sin dato"), "raining_mm": now["precipitation"],
                "wind_kmh": _round(now["wind_speed_10m"]),
            }  # fmt: skip
        return out
