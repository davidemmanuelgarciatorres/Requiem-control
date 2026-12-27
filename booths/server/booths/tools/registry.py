"""Registro de herramientas y política de permisos.

La política vive en código y no depende de lo que diga el modelo: el modelo solo PIDE; aquí se decide.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from booths.settings import UserSettings

if TYPE_CHECKING:
    from booths.core.app import Core


class Risk(StrEnum):
    READ = "lectura"  # no cambia nada
    WRITE = "escritura"  # cambio propio y reversible
    CONFIRM = "sensible"  # sale de BOOTHS o afecta a algo del usuario
    DESTRUCTIVE = "destructiva"  # borra; siempre se confirma


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ToolError(Exception):
    """Fallo esperable que se cuenta tal cual al modelo y al usuario."""


@dataclass
class ToolContext:
    core: "Core"
    run_id: str
    conversation_id: str | None
    user_text: str
    allowed_urls: set[str] = field(default_factory=set)
    locked: bool = False


Handler = Callable[[ToolContext, Any], Awaitable[Any]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[Args]
    risk: Risk
    handler: Handler | None = None  # None: la ejecuta el dispositivo
    external: bool = False  # su resultado contiene texto de terceros
    contained: bool = False  # solo archiva lo investigado: no hace falta confirmar aunque haya texto de terceros
    category: str = "general"

    @property
    def runs_on(self) -> Literal["server", "device"]:
        return "server" if self.handler else "device"

    def definition(self) -> dict[str, Any]:
        schema = self.args.model_json_schema()
        schema.pop("title", None)
        schema.pop("description", None)
        for p in schema.get("properties", {}).values():
            p.pop("title", None)
        return {"name": self.name, "description": self.description, "input_schema": schema}

    def validate(self, raw: dict[str, Any]) -> Args:
        try:
            return self.args.model_validate(raw)
        except ValidationError as e:
            parts = [f"{'.'.join(map(str, x['loc'])) or 'entrada'}: {x['msg']}" for x in e.errors()]
            raise ToolError("Datos no válidos. " + "; ".join(parts)) from e


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str | None = None


def decide(tool: Tool, args: Args, *, tainted: bool, settings: UserSettings, allowed_urls: set[str]) -> Decision:
    """`tainted`: en esta tarea ya se leyó contenido de terceros, que podría intentar dar órdenes."""
    if tool.risk is Risk.DESTRUCTIVE:
        return Decision(False, "Esta acción borra información.")
    if tool.risk is Risk.READ:
        url = getattr(args, "url", None)
        if tainted and url and url not in allowed_urls:
            # Un texto malicioso podría hacer que se envíen datos dentro de una dirección inventada.
            return Decision(False, "La dirección no viene de ti ni de una búsqueda.")
        return Decision(True)
    if tainted and not tool.contained:
        return Decision(False, "Se leyó contenido externo en esta tarea; confirma que esto lo quieres tú.")
    if tool.risk is Risk.CONFIRM and tool.name not in settings.trusted_tools:
        return Decision(False, "Esta acción necesita tu visto bueno.")
    return Decision(True)


class Registry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def add(self, *tools: Tool) -> None:
        for t in tools:
            if t.name in self._tools:
                raise ValueError(f"Herramienta repetida: {t.name}")
            self._tools[t.name] = t

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return [self._tools[k] for k in sorted(self._tools)]

    def offered(self, capabilities: set[str]) -> list[Tool]:
        """Las del dispositivo solo se ofrecen si el cliente conectado sabe ejecutarlas."""
        return [t for t in self.all() if t.runs_on == "server" or t.name in capabilities]
