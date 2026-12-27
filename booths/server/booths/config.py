"""Configuración del proceso (variables BOOTHS_*). Lo que cambia el usuario vive en `SettingsStore`."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BOOTHS_", extra="ignore")

    data_dir: Path = Path.home() / ".booths"
    host: str = "127.0.0.1"
    port: int = 8765
    # Clave maestra Fernet; si falta se genera en data_dir/master.key con permisos 0600.
    master_key: str | None = None
    # Solo para pruebas: servidores que imitan las API de Claude, Gemini y el buscador.
    tavily_url: str = "https://api.tavily.com"
    anthropic_base_url: str | None = None
    gemini_base_url: str | None = None
    gemini_live_url: str | None = None
    secure_cookie: bool = False
    scheduler_seconds: float = 20.0
