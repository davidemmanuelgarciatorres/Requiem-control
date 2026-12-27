"""Búsqueda local híbrida: palabras (FTS5/BM25) + parecido de letras + vectores si hay un modelo de embeddings.

Sin modelo de embeddings la búsqueda NO es semántica: tolera acentos, plurales y erratas, pero no sinónimos.
"""

import re
from array import array
from collections.abc import Callable, Iterable, Sequence

from booths.core.intent import plain
from booths.core.providers import CompatibleProvider, ProviderError
from booths.db import DB
from booths.security import log_error

EmbedderGetter = Callable[[], tuple[CompatibleProvider, str] | None]

STOP = set(
    [
        "a",
        "al",
        "algo",
        "ante",
        "con",
        "como",
        "cual",
        "cuando",
        "de",
        "del",
        "desde",
        "donde",
        "el",
        "ella",
        "en",
        "entre",
        "era",
        "es",
        "esa",
        "ese",
        "eso",
        "esta",
        "este",
        "esto",
        "fue",
        "ha",
        "hay",
        "la",
        "las",
        "le",
        "les",
        "lo",
        "los",
        "me",
        "mi",
        "mis",
        "muy",
        "no",
        "nos",
        "o",
        "para",
        "pero",
        "por",
        "que",
        "quien",
        "se",
        "si",
        "sin",
        "sobre",
        "son",
        "su",
        "sus",
        "te",
        "tu",
        "un",
        "una",
        "uno",
        "y",
        "ya",
        "the",
        "of",
        "and",
        "to",
        "in",
        "is",
        "for",
        "on",
        "what",
        "mis",
        "tengo",
        "tienes",
        "sabes",
        "dime",
    ]
)


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", plain(text)) if len(w) > 1 and w not in STOP]


def _fts_query(terms: Iterable[str]) -> str:
    # Raíz aproximada + prefijo: «robots» encuentra «robótica», «robot»…
    return " OR ".join(f'"{t[: max(4, len(t) - 2)]}"*' for t in dict.fromkeys(terms))


def grams(text: str) -> set[str]:
    t = f"  {' '.join(words(text))} "
    return {t[i : i + 3] for i in range(len(t) - 2)}


def similarity(a: str, b: str) -> float:
    ga, gb = grams(a), grams(b)
    return len(ga & gb) / len(ga | gb) if ga and gb else 0.0


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = sum(x * x for x in a) ** 0.5, sum(x * x for x in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def fts(db: DB, table: str, query: str, limit: int) -> list[str]:
    terms = words(query)
    if not terms:
        return []
    rows = db.all(
        f"SELECT ref FROM {table} WHERE {table} MATCH ? ORDER BY bm25({table}) LIMIT ?", _fts_query(terms), limit
    )
    return [r["ref"] for r in rows]


def fuse(rankings: list[list[str]], limit: int) -> list[str]:
    """Fusión por rango recíproco."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for i, ref in enumerate(ranking):
            scores[ref] = scores.get(ref, 0) + 1 / (60 + i)
    return sorted(scores, key=lambda r: -scores[r])[:limit]


class Vectors:
    """Índice semántico opcional. `get_embedder` devuelve (proveedor, modelo) o None si no está configurado."""

    def __init__(self, db: DB, get_embedder: EmbedderGetter) -> None:
        self.db = db
        self.get_embedder = get_embedder

    @property
    def enabled(self) -> bool:
        return self.get_embedder() is not None

    async def rank(self, prefix: str, query: str, limit: int, minimum: float = 0.35) -> list[str]:
        emb = self.get_embedder()
        if not emb:
            return []
        try:
            [q] = await emb[0].embed(emb[1], [query])
        except (ProviderError, ValueError) as e:
            log_error(self.db, "vectores", str(e))
            return []
        scored = []
        rows = self.db.all("SELECT ref, vec FROM vectors WHERE model=? AND ref LIKE ?", emb[1], prefix + "%")
        for r in rows:
            v = array("f")
            v.frombytes(r["vec"])
            score = cosine(q, v)
            if score >= minimum:
                scored.append((score, r["ref"].removeprefix(prefix)))
        return [ref for _, ref in sorted(scored, reverse=True)[:limit]]

    async def index_pending(self, batch: int = 32) -> int:
        """Calcula los vectores que falten (lo llama el planificador en segundo plano)."""
        emb = self.get_embedder()
        if not emb:
            return 0
        rows = self.db.all(
            """SELECT ref, body FROM (
                 SELECT 'm:'||id AS ref, subject||': '||content AS body FROM memories
                 UNION ALL SELECT 'c:'||id, text FROM chunks) x
               WHERE NOT EXISTS (SELECT 1 FROM vectors v WHERE v.ref=x.ref AND v.model=?) LIMIT ?""",
            emb[1], batch,
        )  # fmt: skip
        if not rows:
            return 0
        vectors = await emb[0].embed(emb[1], [r["body"] for r in rows])
        with self.db.tx():
            for r, v in zip(rows, vectors, strict=True):
                self.db.run(
                    "INSERT OR REPLACE INTO vectors(ref, model, vec) VALUES(?,?,?)", r["ref"], emb[1],
                    array("f", v).tobytes(),
                )  # fmt: skip
        return len(rows)
