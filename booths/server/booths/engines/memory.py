"""Memoria personal: siempre bajo control del usuario."""

import json
from typing import Literal

from booths import clock
from booths.core.intent import plain
from booths.db import DB, Row, dumps, new_id
from booths.engines.search import Vectors, fts, fuse, similarity

Kind = Literal["perfil", "preferencia", "proyecto", "objetivo", "dato"]


class Memory:
    def __init__(self, db: DB, vectors: Vectors) -> None:
        self.db = db
        self.vectors = vectors

    @staticmethod
    def _out(row: Row) -> Row:
        return {**row, "conflicts": json.loads(row["conflicts"])}

    def all(self, status: str | None = None) -> list[Row]:
        rows = (
            self.db.all("SELECT * FROM memories WHERE status=? ORDER BY updated_at DESC", status)
            if status
            else self.db.all("SELECT * FROM memories WHERE status!='archivada' ORDER BY updated_at DESC")
        )
        return [self._out(r) for r in rows]

    def get(self, id_: str) -> Row | None:
        r = self.db.one("SELECT * FROM memories WHERE id=?", id_)
        return self._out(r) if r else None

    def conflicts(self, subject: str, content: str, ignore: str | None = None) -> list[Row]:
        """Recuerdos activos sobre lo mismo que dicen otra cosa. Es una sospecha, no un veredicto."""
        found = []
        for m in self.all("activa"):
            if m["id"] == ignore or plain(m["content"]) == plain(content):
                continue
            same_subject = plain(m["subject"]) == plain(subject) or similarity(m["subject"], subject) > 0.6
            if same_subject or similarity(m["content"], content) > 0.55:
                found.append(m)
        return found

    def save(self, *, kind: Kind, subject: str, content: str, approved: bool, source: str) -> Row:
        with self.db.tx():
            for m in self.all():
                if plain(m["content"]) == plain(content) and plain(m["subject"]) == plain(subject):
                    if approved and m["status"] == "pendiente":
                        return self.update(m["id"], status="activa")
                    return m
            clash = self.conflicts(subject, content)
            row: Row = {
                "id": new_id(), "kind": kind, "subject": subject, "content": content,
                "status": "activa" if approved else "pendiente", "source": source,
                "conflicts": dumps([c["id"] for c in clash]), "created_at": clock.iso(), "updated_at": clock.iso(),
            }  # fmt: skip
            self.db.insert("memories", row)
            self._index(row)
        return self._out(row)

    def _index(self, row: Row) -> None:
        self.db.run("DELETE FROM memories_fts WHERE ref=?", row["id"])
        self.db.run("DELETE FROM vectors WHERE ref=?", "m:" + row["id"])
        self.db.insert("memories_fts", {"ref": row["id"], "body": f"{row['subject']} {row['content']}"})

    def update(
        self, id_: str, *, content: str | None = None, subject: str | None = None, status: str | None = None
    ) -> Row:
        with self.db.tx():
            row = self.db.one("SELECT * FROM memories WHERE id=?", id_)
            if not row:
                raise KeyError(id_)
            row.update({k: v for k, v in {"content": content, "subject": subject, "status": status}.items() if v})
            clash = self.conflicts(row["subject"], row["content"], ignore=id_)
            row["conflicts"], row["updated_at"] = dumps([c["id"] for c in clash]), clock.iso()
            self.db.update("memories", id_, {k: v for k, v in row.items() if k != "id"})
            self._index(row)
            self._refresh_conflicts()
        return self._out(row)

    def _refresh_conflicts(self) -> None:
        """Quita de las listas de conflicto lo que ya no existe o dejó de estar activo."""
        active = {m["id"] for m in self.all("activa")}
        for m in self.all():
            left = [c for c in m["conflicts"] if c in active]
            if left != m["conflicts"]:
                self.db.update("memories", m["id"], {"conflicts": dumps(left)})

    def delete(self, id_: str) -> bool:
        """Borrado real, también de los índices."""
        with self.db.tx():
            self.db.run("DELETE FROM memories_fts WHERE ref=?", id_)
            self.db.run("DELETE FROM vectors WHERE ref=?", "m:" + id_)
            ok = self.db.run("DELETE FROM memories WHERE id=?", id_) > 0
            self._refresh_conflicts()
        return ok

    async def search(self, query: str, limit: int = 6) -> list[Row]:
        active = {m["id"]: m for m in self.all("activa")}
        near = sorted(
            ((similarity(query, f"{m['subject']} {m['content']}"), i) for i, m in active.items()), reverse=True
        )
        ranked = fuse(
            [
                fts(self.db, "memories_fts", query, limit * 3),
                [i for s, i in near if s > 0.12][: limit * 2],
                await self.vectors.rank("m:", query, limit * 2),
            ],
            limit * 3,
        )
        return [active[i] for i in ranked if i in active][:limit]

    async def context(self, query: str) -> list[Row]:
        """Lo que acompaña a cada mensaje: quién es, qué prefiere y qué busca, y lo relacionado con la pregunta."""
        base = self.about()
        seen = {m["id"] for m in base}
        return base + [m for m in await self.search(query, 6) if m["id"] not in seen]

    def about(self, size: int = 3000) -> list[Row]:
        """Lo que hace falta para tratar bien al usuario en cualquier tema: lo más reciente, hasta un tamaño razonable."""
        out = []
        for m in self.all("activa"):
            if m["kind"] in ("perfil", "preferencia", "objetivo"):
                size -= len(m["subject"]) + len(m["content"])
                if size < 0:
                    break
                out.append(m)
        return out
