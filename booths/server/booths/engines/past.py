"""Lo hablado en otras conversaciones, para que el usuario no tenga que repetirse. Todo es búsqueda local: no gasta."""

import re
from collections.abc import Callable

from booths.core.intent import is_order, plain
from booths.db import DB, Row
from booths.engines.search import fts, words

# «¿Qué decidimos de…?»: señala una plática anterior, pero esas palabras no dicen de qué iba.
REFERS = re.compile(
    r"\b(decidimos|quedamos|hablamos|platicamos|vimos|hicimos|dijimos|dijiste|contaste|recomendaste|propusiste|"
    r"te (dije|conte|comente|pregunte|pedi|mande)|acuerdas|recuerdas|la otra vez|la vez pasada|el otro dia|ayer|antier|"
    r"lo de siempre|como te decia)\b"
)
# Palabras que salen en cualquier conversación: no dicen de qué va.
VAGUE = frozenset(
    re.findall(
        r"\w+",
        "ayer antier hoy otra otro otras otros vez veces dia dias pasada cosa cosas algo alguien nada nadie todo toda todos todas "
        "quiero quieres puedes puedo hacer haces hago haz hice hizo booths favor gracias decia dije dijimos ahora luego despues "
        "antes bien mal mejor peor mas menos mucho mucha muchos muchas poco poca casi solo cuanto cuanta cuantos cuantas cuando "
        "donde cual cuales quien quienes nuevo nueva bueno buena buenos buenas grande tiempo hora horas semana mes ano anos manera "
        "forma parte ejemplo gente persona personas ayudas ayudame ayuda explicame explica dame pasame ponme pon hazme siguiente "
        "seguimos sigamos sigue sigo entonces aqui alli esto eso estos esas gusta gustan creo siento bro wey guey neta oye jaja "
        "sirve funciona salio sale paso pasa tema recomiendame recomienda cuentame idea ideas muy tambien siempre nunca seguro tiene tienen "
        "digo dice dices pongo pones temprano manana tarde noche",
    )
)
# Un verbo suelto («comprar», «jugando») coincide con demasiadas cosas: solo cuenta junto a otra palabra.
VERB = re.compile(r"(ar|er|ir|ando|iendo|arlo|erlo|irlo|arla|erla|irla|arme|erme|irme|andose|iendose)$")


def _same(a: str, b: str) -> bool:
    """La misma palabra, salvo género y número: «becas» y «beca», pero no «capital» y «capitán»."""
    a, b = (re.sub(r"(es|[aeo]?s|[aeo])$", "", w) if len(w) > 3 else w for w in (a, b))
    return a == b


def _short(text: str, size: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


class Past:
    def __init__(self, db: DB, at_home: Callable[[], bool]) -> None:
        """`at_home`: ¿contesta solo el modelo propio del usuario? Lo hablado con él no sale hacia un servicio en la nube."""
        self.db = db
        self.at_home = at_home

    def _exchange(self, run_id: str) -> Row | None:
        """Lo que se dijo en una vuelta. Si hubo textos de terceros de por medio, solo la parte del usuario."""
        rows = self.db.all(
            "SELECT m.role, m.text, m.created_at, m.conversation_id, r.status, r.tainted, c.title FROM messages m "
            "JOIN runs r ON r.id=m.run_id JOIN conversations c ON c.id=m.conversation_id "
            "WHERE m.run_id=? AND r.kind='chat' AND (? OR COALESCE(r.provider,'')!='compatible') AND NOT COALESCE(json_extract(r.state,'$.locked'),0) ORDER BY m.id",
            run_id,
            self.at_home(),
        )
        said = next((m for m in rows if m["role"] == "user"), None)
        if not said or not said["text"]:
            return None
        answer = next((m["text"] for m in rows if m["role"] == "assistant"), "")
        if said["tainted"] or said["status"] != "terminada":
            answer = ""
        return {"at": said["created_at"], "date": said["created_at"][:10], "title": said["title"], "conversation_id": said["conversation_id"],
                "user": said["text"], "booths": answer}  # fmt: skip

    def search(self, query: str, *, besides: str | None = None, limit: int = 3, sure: bool = True) -> list[Row]:
        """`sure`: solo si viene al caso (se añade sin que nadie lo pida). `besides`: la conversación actual."""
        told = bool(REFERS.search(plain(query)))
        terms = [w for w in words(REFERS.sub(" ", plain(query))) if len(w) > 2 and not w.isdigit() and w not in VAGUE]
        stems = {w[: max(4, len(w) - 2)]: w for w in terms}
        found: dict[str, tuple[int, str, int, Row]] = {}
        for i, ref in enumerate(fts(self.db, "messages_fts", " ".join(terms), 150)):
            run_id = self.db.value("SELECT run_id FROM messages WHERE id=?", int(ref))
            if not run_id or run_id in found or not (x := self._exchange(run_id)):
                continue
            if x["conversation_id"] == besides or (sure and is_order(x["user"])):
                continue
            said, answered = words(x["user"]), words(x["booths"])
            hits = [s for s in stems if any(w == s or (len(s) > 3 and w.startswith(s)) for w in said + answered)]
            if len(hits) >= 2 or (hits and (told or not sure or self._clear(stems[hits[0]], said, answered))):
                found[run_id] = (len(hits), x["at"], -i, x)
        best = sorted(found.values(), key=lambda f: f[:3], reverse=True)  # a igualdad, lo último que se dijo
        if sure and best:
            best = [f for f in best if f[0] * 2 > best[0][0]]  # lo que apenas coincide solo estorba
        return [self._out(x) for *_, x in best[:limit]]

    @staticmethod
    def _clear(word: str, said: list[str], answered: list[str]) -> bool:
        """¿Basta esa palabra para saber que se habla de lo mismo? Las cortas, solo si las dijo el usuario."""
        if len(word) > 4 and VERB.search(word):
            return False
        return any(_same(word, w) for w in (said + answered if len(word) > 5 else said))

    def recent(self, besides: str | None = None, limit: int = 3) -> list[Row]:
        """De qué fueron las últimas conversaciones, sin contar órdenes sueltas."""
        out: list[Row] = []
        for c in self.db.all(
            "SELECT id FROM conversations WHERE id!=? ORDER BY updated_at DESC LIMIT 30", besides or ""
        ):  # fmt: skip
            for r in self.db.all(
                "SELECT id FROM runs WHERE conversation_id=? ORDER BY created_at DESC LIMIT 3", c["id"]
            ):
                if (x := self._exchange(r["id"])) and len(x["user"]) > 12 and not is_order(x["user"]):
                    out.append(self._out(x))
                    break
            if len(out) == limit:
                break
        return out

    @staticmethod
    def _out(x: Row) -> Row:
        return {"date": x["date"], "title": _short(x["title"], 60), "user": _short(x["user"], 300),
                "booths": _short(x["booths"], 450)}  # fmt: skip
