"""Estado compartido de la aplicación (inyectado en cada petición)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..analysis.stats import Dataset, load_dataset
from .config import DATA_DIR, Settings
from .crypto import Cipher, resolve_key
from .db import Database
from .security import RateLimiter

PUBLISHABLE = {"verificado", "referencia_publica"}


@dataclass
class AppContext:
    settings: Settings
    db: Database
    cipher: Cipher
    limiter: RateLimiter
    dataset: Dataset
    directory: dict
    data_dir: Path = field(default=DATA_DIR)

    @classmethod
    def build(cls, settings: Settings, data_dir: Path = DATA_DIR) -> AppContext:
        db = Database(settings.db_path)
        db.migrate()
        directory = json.loads((data_dir / "directory" / "instituciones.json").read_text("utf-8"))
        return cls(
            settings=settings,
            db=db,
            cipher=Cipher(resolve_key(settings)),
            limiter=RateLimiter(),
            dataset=load_dataset(data_dir, settings.demo_data),
            directory=directory,
            data_dir=data_dir,
        )

    def reload_dataset(self) -> None:
        self.dataset = load_dataset(self.data_dir, self.settings.demo_data)


def public_directory(directory: dict) -> list[dict]:
    """Filtra contactos no verificados: nunca se publica un teléfono o sitio sin comprobar."""
    out = []
    for inst in directory["institutions"]:
        visible = [
            {k: v for k, v in c.items() if k != "verification"} | {"verification_status": c["verification"]["status"],
                                                                   "checked_on": c["verification"].get("checked_on")}
            for c in inst["contacts"]
            if c["verification"]["status"] in PUBLISHABLE
        ]  # fmt: skip
        hidden = len(inst["contacts"]) - len(visible)
        website_ok = any(c["type"] == "web" and c["value"] == inst.get("website") for c in visible)
        out.append(
            {
                **{k: v for k, v in inst.items() if k not in {"contacts", "website"}},
                "contacts": visible,
                "website": inst.get("website") if website_ok else None,
                "pending_contacts": hidden,
                "contact_status": "verificado" if visible else "pendiente_de_verificacion",
            }
        )
    return sorted(out, key=lambda i: (i.get("priority", 99), i["name"]))
