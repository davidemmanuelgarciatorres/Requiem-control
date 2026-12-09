#!/usr/bin/env python3
"""Registra la verificación HUMANA de un contacto del directorio.

Antes de ejecutar, la persona responsable debe abrir el sitio oficial de la institución y confirmar el dato.
Uso: python scripts/verify_directory.py <id_institucion> <valor_contacto> "<método: URL oficial consultada>" <iniciales>
Ejemplo: python scripts/verify_directory.py fgr "800 008 5400" "https://www.gob.mx/fgr (sección Contacto)" ABC
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "data" / "directory" / "instituciones.json"


def main() -> None:
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    inst_id, value, method, by = sys.argv[1:]
    if not method.startswith("https://"):
        sys.exit("El método debe comenzar con la URL https oficial consultada.")
    data = json.loads(PATH.read_text("utf-8"))
    for inst in data["institutions"]:
        if inst["id"] == inst_id:
            for c in inst["contacts"]:
                if c["value"] == value:
                    c["verification"] = {"status": "verificado", "checked_on": dt.date.today().isoformat(),
                                         "method": method, "by": by}  # fmt: skip
                    data["updated_at"] = dt.date.today().isoformat()
                    PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")
                    print(f"Verificado: {inst['name']} — {value}")
                    return
            sys.exit("Contacto no encontrado en esa institución. Agréguelo primero al JSON con estado 'pendiente'.")
    sys.exit("Institución no encontrada.")


if __name__ == "__main__":
    main()
