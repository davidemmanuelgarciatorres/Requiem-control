"""Aprender del usuario sin quitarle el control: al acabar una plática se busca qué merece recordarse y se le PROPONE.

Lo propuesto queda «pendiente»: ni se usa ni acompaña a ningún mensaje hasta que el usuario lo aprueba en Memoria.
Solo trabaja con un modelo que no cueste, con lo que ya se le mandó a ese mismo modelo, y nunca con el teléfono bloqueado.
"""

import json
import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, get_args

from booths import clock
from booths.core.costs import BudgetExceeded
from booths.core.intent import is_order, plain
from booths.core.personality import LEARN_PROMPT
from booths.core.providers import Provider, ProviderError, TurnRequest
from booths.db import Row
from booths.engines.memory import Kind
from booths.engines.search import similarity
from booths.security import log_error

if TYPE_CHECKING:
    from booths.core.app import Core

IDLE = timedelta(minutes=10)  # la plática ya terminó
PAUSE = timedelta(minutes=30)  # tras un fallo o sin cuota: lo primero es contestar al usuario
PER_DAY = 10  # revisiones: que la cuota gratuita sea para hablar
WAITING = 10  # propuestas sin contestar: más ya sería dar la lata
ENOUGH = 60  # letras: con menos no hay nada que aprender
PURPOSE = "aprender"
SECRET = re.compile(r"\d[\d \-]{6,}\d|\b(contrasena|password|clave|nip|cvv|pin|token|tarjeta|curp|clabe)\b")


def _flat(text: str) -> str:
    return " ".join(re.findall(r"\w+", plain(text)))


class Learner:
    def __init__(self, core: "Core") -> None:
        self.core = core
        self.db = core.db
        self._rest_until: datetime | None = None

    def _free(self) -> tuple[Provider, str] | None:
        s = self.core.settings.current
        for provider, model in self.core.candidates("economy", quick=True):
            if provider.name == "gemini" and not s.gemini_paid:
                return provider, model
            if provider.name == "compatible" and not s.compatible_price_in and not s.compatible_price_out:
                return provider, model
        return None

    async def review(self) -> int:
        """Una conversación por vuelta. Devuelve cuántas propuestas nuevas hay."""
        now = clock.now()
        if not self.core.settings.current.learn or (self._rest_until and now < self._rest_until):
            return 0
        talk = self.db.one(
            "SELECT c.id, c.learned_upto, MAX(m.id) AS last FROM conversations c JOIN messages m ON m.conversation_id=c.id "
            "WHERE c.updated_at<? AND m.id>c.learned_upto GROUP BY c.id ORDER BY c.updated_at LIMIT 1",
            clock.iso(now - IDLE),
        )
        if not talk or self.db.value("SELECT COUNT(*) FROM runs WHERE status='en_marcha'"):
            return 0
        today = clock.iso(now - timedelta(days=1))
        if (
            not (who := self._free())
            or len(self.core.memory.all("pendiente")) >= WAITING
            or self.db.value("SELECT COUNT(*) FROM usage WHERE purpose=? AND ts>?", PURPOSE, today) >= PER_DAY
        ):
            return 0
        provider, model = who
        # Lo que contestó otro modelo, o ninguno, no se le enseña ahora a este.
        rows = self.db.all(
            "SELECT m.role, m.text, m.run_id, r.tainted FROM messages m JOIN runs r ON r.id=m.run_id "
            "WHERE m.conversation_id=? AND m.id>? AND m.id<=? AND r.kind='chat' AND r.provider=? "
            "AND NOT COALESCE(json_extract(r.state,'$.locked'),0) ORDER BY m.id",
            talk["id"], talk["learned_upto"], talk["last"], provider.name,
        )  # fmt: skip
        mine = [m["text"] for m in rows if m["role"] == "user" and not is_order(m["text"])]
        found: list[Row] = []
        if sum(map(len, mine)) >= ENOUGH:
            try:
                found = await self._ask(provider, model, rows)
            except (ProviderError, BudgetExceeded) as e:
                log_error(self.db, PURPOSE, str(e))
                self._rest_until = now + PAUSE
                return 0
        self.db.update("conversations", talk["id"], {"learned_upto": talk["last"]})
        new = [m for x in found[:3] if (m := self._propose(x, " ".join(mine)))]
        if new:
            self._tell(new)
        return len(new)

    async def _ask(self, provider: Provider, model: str, rows: list[Row]) -> list[Row]:
        s = self.core.settings.current
        known = [f"- {m['subject']}: {m['content']}" for m in self.core.memory.all()]
        talk = "\n".join(
            f"{'Usuario' if m['role'] == 'user' else 'Asistente'}: {m['text'][: 3000 if m['role'] == 'user' else 300]}"
            for m in rows
            if m["role"] == "user" or not m["tainted"]
        )
        body = (
            f"<ya_sabido>\n{s.profile[:6000]}\n" + "\n".join(known)[:4000] + "\n</ya_sabido>\n"
            f"<conversacion>\n{talk[-20_000:]}\n</conversacion>"
        )
        req = TurnRequest(model="", system=LEARN_PROMPT, messages=[{"role": "user", "content": body}], max_tokens=1500)

        async def silent(_: str) -> None:
            return None

        run_id = str(rows[-1]["run_id"])
        turn, _ = await self.core.orchestrator.call(provider, model, req, run_id, s.run_budget, PURPOSE, silent)
        listed = re.search(r"\[.*\]", turn.text, re.S)
        try:
            data: Any = json.loads(listed.group()) if listed else []
        except ValueError:
            return []
        return [x for x in data if isinstance(x, dict)]

    def _propose(self, x: Row, said: str) -> Row | None:
        """El modelo propone; aquí se comprueba. Sin una cita que el usuario haya escrito de verdad, no pasa."""
        kind, subject, content, quote = (str(x.get(k) or "").strip() for k in ("tipo", "tema", "contenido", "cita"))
        if kind not in get_args(Kind) or not subject or not content or len(subject) > 200 or len(content) > 400:
            return None
        if (
            len(_flat(quote)) < 8
            or _flat(quote) not in _flat(said)
            or SECRET.search(plain(f"{subject} {content} {quote}"))
        ):
            return None
        for m in self.core.memory.all():
            if similarity(f"{m['subject']} {m['content']}", f"{subject} {content}") > 0.6:
                return None
        known: Kind = kind  # type: ignore[assignment]
        return self.core.memory.save(kind=known, subject=subject, content=content, approved=False, source="propuesta")

    def _tell(self, new: list[Row]) -> None:
        """Un aviso al día como mucho; en Memoria están todas."""
        if self.db.value("SELECT COUNT(*) FROM notifications WHERE kind='memoria' AND created_at>?",
                         clock.iso(clock.now() - timedelta(hours=20))):  # fmt: skip
            return
        self.core.agenda.notify("memoria", "¿Me quedo con esto?", " ".join(m["content"] for m in new)[:280]
                                + " Decide en Memoria.")  # fmt: skip
