"""El clima, con respuestas como las que documenta Open-Meteo."""

import asyncio
from datetime import datetime

import pytest
from conftest import use

from booths import clock

PLACES = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
DAYS = [f"2026-03-{d:02}" for d in range(2, 9)]  # el 2 es lunes


def spot(name, admin1, country, timezone, latitude):
    return {
        "name": name,
        "admin1": admin1,
        "country": country,
        "timezone": timezone,
        "latitude": latitude,
        "longitude": 1,
    }


@pytest.fixture
def sky(web, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: datetime.fromisoformat("2026-03-02T20:10:00+00:00"))
    web[PLACES + "?name=Guadalajara"] = {"results": [
        spot("Guadalajara", "Castilla-La Mancha", "España", "Europe/Madrid", 40.6),
        spot("Guadalajara", "Jalisco", "México", "America/Mexico_City", 20.7)]}  # fmt: skip
    web[PLACES + "?name=guadalajara"] = web[PLACES + "?name=Guadalajara"]
    web[PLACES] = {"generationtime_ms": 0.5}  # así contesta cuando no encuentra nada
    web[FORECAST] = {
        "current": {"time": "2026-03-02T14:00", "temperature_2m": 27.6, "apparent_temperature": 26.1, "precipitation": 0,
                    "relative_humidity_2m": 30, "weather_code": 2, "wind_speed_10m": 9.4},
        "daily": {"time": DAYS, "weather_code": [80, 95, 0, 1, 2, 3, 61], "temperature_2m_max": [29.4] * 7,
                  "temperature_2m_min": [12.5] * 7, "precipitation_probability_max": [55, 90, 0, 0, 5, 10, 70],
                  "precipitation_sum": [1.2] * 7, "wind_speed_10m_max": [20.3] * 7},
        "hourly": {"time": [f"{d}T{h:02}:00" for d in DAYS for h in range(24)],
                   "precipitation_probability": [55 if h in (9, 18, 19) else 0 for _ in DAYS for h in range(24)]},
    }  # fmt: skip


def result(model):
    return model.requests[-1]["messages"][-1]["content"]


def test_weather_where_the_user_lives(chat, client, model, gemini, sky):
    client.patch("/api/settings", json={"profile": "Vivo en Guadalajara, estudio."})
    model.queue = [[use("weather")], "Lleva algo: a las seis puede llover."]
    run = chat.send("¿necesito paraguas?")
    assert run["status"] == "terminada" and [a["status"] for a in run["actions"]] == ["hecha"]
    said = result(model)
    assert "Jalisco" in said and "España" not in said  # la de su zona, no la que se llama igual
    assert '"temp_c": 28' in said and "medio nublado" in said and "Open-Meteo.com" in said
    assert '["18:00", "19:00"]' in said  # la lluvia de las 9 ya pasó


def test_a_big_city_wins_over_a_village_with_its_name(core, web, sky):
    """Pasó con el servicio real: «Monterrey» daba un pueblo de Guerrero, y «Madrid» uno de Colima."""

    def place(name, admin1, code, timezone, people):
        return {**spot(name, admin1, "", timezone, 1), "country_code": code, "population": people}

    web[PLACES + "?name=Monterrey"] = {"results": [
        place("Monterrey", "Estado de Guerrero", "MX", "America/Mexico_City", 300),
        place("Monterrey", "Estado de Nuevo León", "MX", "America/Monterrey", 1_135_512)]}  # fmt: skip
    web[PLACES + "?name=Madrid"] = {"results": [
        place("Madrid", "Estado de Colima", "MX", "America/Mexico_City", 3_790),
        place("Madrid", "Comunidad Autónoma de Madrid", "ES", "Europe/Madrid", 3_255_944)]}  # fmt: skip
    web[PLACES + "?name=Santiago+de+Quer"] = {"results": [
        place("Querétaro", "Estado de Querétaro", "MX", "America/Mexico_City", 794_789)]}  # fmt: skip
    web[PLACES] = web.pop(PLACES)  # el caso general, al final: gana la primera dirección que coincide
    where = lambda text: asyncio.run(core.weather.forecast(text, "America/Mexico_City"))["place"]  # noqa: E731
    assert (where("Monterrey"), where("Madrid")) == ("Monterrey, Nuevo León", "Madrid, Madrid")
    assert where("querétaro") == "Querétaro, Querétaro"


def test_the_user_can_ask_for_another_place_and_day(chat, model, gemini, sky):
    model.queue = [[use("weather", place="Guadalajara, España", day="2026-03-03")], "Tormenta."]
    chat.send("¿y mañana en Guadalajara de España?")
    said = result(model)
    assert "Castilla-La Mancha" in said and "tormenta" in said and "chubascos" not in said and '"now"' not in said


@pytest.mark.parametrize("args, says", [
    ({"place": "Xyzwq"}, "No encuentro «Xyzwq»"), ({}, "Falta la ciudad"),
    ({"place": "Guadalajara", "day": "2026-04-20"}, "Solo hay pronóstico de 2026-03-02 a 2026-03-08"),
])  # fmt: skip
def test_what_it_cannot_know_it_says(chat, model, gemini, sky, args, says):
    model.queue = [[use("weather", **args)], "No pude."]
    run = chat.send("¿qué tiempo hace?")
    assert run["actions"][0]["status"] == "fallida" and says in result(model)


def test_a_broken_service_is_not_disguised(chat, web, model, gemini, sky):
    web[FORECAST] = {"reason": "Cannot initialize", "error": True}
    model.queue = [[use("weather", place="Guadalajara")], "No pude."]
    chat.send("¿qué tiempo hace en Guadalajara?")
    assert "cambió su formato" in result(model)


def test_a_locked_phone_does_not_tell_where_the_user_lives(chat, client, model, gemini, sky):
    client.patch("/api/settings", json={"profile": "Vivo en Guadalajara."})
    model.queue = [[use("weather")], "¿De qué ciudad?", [use("weather", place="Guadalajara")], "28 grados."]
    chat.send("¿va a llover?", locked=True)
    assert "Falta la ciudad" in result(model)
    chat.send("en Guadalajara", locked=True)
    assert "Jalisco" in result(model)


def test_it_does_not_block_later_actions(chat, model, gemini, sky):
    model.queue = [[use("weather", place="Guadalajara")],
                   [use("reminder_add", "tu_2", text="paraguas", at="2026-03-02T17:30")], "Te aviso."]  # fmt: skip
    assert chat.send("si va a llover, recuérdame el paraguas")["status"] == "terminada"


@pytest.mark.parametrize("text, says", [
    ("¿qué clima hace en Guadalajara?", ["Jalisco", "Ahora 28 grados", "55 %", "a partir de las 18:00"]),
    ("¿va a llover mañana en Guadalajara?", ["Ese día, tormenta", "90 %"]),
    ("¿va a llover?", ["Falta la ciudad"]),
])  # fmt: skip
def test_without_a_model_it_also_works(chat, sky, text, says):
    run = chat.send(text)
    assert run["provider"] == "limitado"
    assert all(s in run["message"]["text"] for s in says), run["message"]["text"]
