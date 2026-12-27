"""Preferencias del usuario, validadas y guardadas en la base de datos."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from booths import clock
from booths.db import DB, dumps

ProviderName = Literal["gemini", "anthropic", "compatible"]


class UserSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_name: str = Field("", max_length=60)
    timezone: str = "UTC"
    humor: Literal["bajo", "normal", "alto"] = "normal"
    # Lo que el usuario cuenta de sí mismo. Viaja con cada petición al modelo, salvo con el teléfono bloqueado.
    profile: str = Field("", max_length=20_000)
    # Al acabar una plática, proponer qué recordar del usuario. Nada se usa hasta que lo aprueba.
    learn: bool = True
    # Voz propia de BOOTHS (voces de catálogo de Gemini); «telefono» usa la de Android.
    voice: Literal["Algenib", "Charon", "Umbriel", "Zubenelgenubi", "Gacrux", "Sulafat", "telefono"] = "Algenib"
    # Cuánto interviene en una plática sin que lo llamen.
    talk_level: Literal["llamado", "justo", "activo"] = "justo"

    # Coste. En dólares; 0 = no gastar nada.
    daily_budget: float = Field(0.25, ge=0, le=1000)
    monthly_budget: float = Field(3.0, ge=0, le=10000)
    run_budget: float = Field(0.10, ge=0, le=100)
    mode: Literal["economico", "equilibrado", "maximo"] = "economico"

    # Modelos de Claude por nivel.
    model_economy: str = "claude-haiku-5-5"
    model_standard: str = "claude-sonnet-5-6"
    model_advanced: str = "claude-opus-5-6"

    # Gemini: el cerebro por defecto. Con facturación activada en Google deja de ser gratis y se cuenta su precio.
    # «auto»: el más capaz para pensar y uno ligero para órdenes sueltas; si a uno se le acaba la cuota, sigue otro.
    # 2.5 Flash-Lite solo está abierto a quien ya usaba modelos 2.5.
    gemini_brain: Literal["auto", "gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash",
                          "gemini-3.5-flash-lite", "gemini-2.5-flash-lite"] = "auto"  # fmt: skip
    gemini_paid: bool = False

    # Proveedor alternativo con protocolo de OpenAI: Ollama local o un nivel gratuito.
    provider_order: list[ProviderName] = ["gemini", "compatible", "anthropic"]
    compatible_url: str = ""
    compatible_model: str = ""
    compatible_vision: bool = False
    compatible_embeddings: str = ""
    compatible_price_in: float = Field(0, ge=0)
    compatible_price_out: float = Field(0, ge=0)

    # Límites de ejecución.
    max_steps: int = Field(12, ge=1, le=40)
    max_run_seconds: int = Field(300, ge=30, le=3600)

    # Herramientas de riesgo medio que el usuario ha decidido no confirmar cada vez.
    trusted_tools: list[str] = []

    # Buscador propio opcional (SearXNG), p. ej. http://localhost:8080
    searxng_url: str = ""

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if not clock.valid_zone(v):
            raise ValueError("Zona horaria desconocida")
        return v

    @field_validator("compatible_url", "searxng_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("Debe empezar por http:// o https://")
        return v


class SettingsStore:
    def __init__(self, db: DB) -> None:
        self.db = db
        raw = db.value("SELECT value FROM settings WHERE key='user'")
        saved = json.loads(raw) if raw else {}
        known = {k: v for k, v in saved.items() if k in UserSettings.model_fields}
        # Hasta la 0.3 solo había Flash-Lite. El 3.5 venía puesto; el 2.5 había que elegirlo, y esa elección se respeta.
        if saved.get("gemini_model") == "gemini-2.5-flash-lite":
            known.setdefault("gemini_brain", "gemini-2.5-flash-lite")
        self.current = UserSettings(**known)

    def update(self, changes: dict[str, object]) -> UserSettings:
        new = UserSettings.model_validate({**self.current.model_dump(), **changes})
        self.db.run(
            "INSERT INTO settings(key, value) VALUES('user', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            dumps(new.model_dump()),
        )
        self.current = new
        return new
