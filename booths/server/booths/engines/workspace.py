"""Carpeta de trabajo de BOOTHS. No puede salir de ella; lo borrado va a una papelera."""

from pathlib import Path

from booths import clock
from booths.db import Row

MAX_FILE = 2_000_000


class WorkspaceError(ValueError):
    pass


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str) -> Path:
        p = (self.root / name).resolve()  # resuelve «..» y enlaces simbólicos antes de comparar
        if p == self.root or not p.is_relative_to(self.root) or ".papelera" in p.relative_to(self.root).parts:
            raise WorkspaceError("Esa ruta está fuera de la carpeta de trabajo.")
        return p

    def all(self) -> list[Row]:
        out = []
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root)
            if p.is_file() and not p.is_symlink() and ".papelera" not in rel.parts:
                out.append({"path": rel.as_posix(), "bytes": p.stat().st_size})
        return out[:500]

    def read(self, name: str) -> str:
        p = self._path(name)
        if not p.is_file():
            raise WorkspaceError("No existe ese archivo.")
        if p.stat().st_size > MAX_FILE:
            raise WorkspaceError("El archivo es demasiado grande.")
        try:
            return p.read_text("utf-8")
        except UnicodeDecodeError as e:
            raise WorkspaceError("No es un archivo de texto. Súbelo a Conocimiento para procesarlo.") from e

    def write(self, name: str, text: str, *, overwrite: bool) -> Row:
        p = self._path(name)
        if len(text.encode()) > MAX_FILE:
            raise WorkspaceError("El contenido es demasiado grande.")
        if p.is_dir():
            raise WorkspaceError("Ahí hay una carpeta.")
        if p.exists():
            if not overwrite:
                raise WorkspaceError(
                    "Ya existe. Usa overwrite=true para reemplazarlo (se guarda copia en la papelera)."
                )
            self._trash(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, "utf-8")
        if p.read_text("utf-8") != text:
            raise WorkspaceError("El archivo no quedó bien escrito.")
        return {"path": p.relative_to(self.root).as_posix(), "bytes": p.stat().st_size, "verified": True}

    def _trash(self, p: Path) -> str:
        bin_ = self.root / ".papelera"
        bin_.mkdir(exist_ok=True)
        target = bin_ / f"{clock.now().strftime('%Y%m%d-%H%M%S-%f')}-{p.name}"
        p.replace(target)
        return target.name

    def delete(self, name: str) -> str:
        p = self._path(name)
        if not p.is_file():
            raise WorkspaceError("No existe ese archivo.")
        return self._trash(p)
