"""Modo limitado: sin modelo de IA ni gasto. Entiende órdenes frecuentes y usa las mismas herramientas y permisos."""

import asyncio
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from booths import clock
from booths.core.intent import plain
from booths.core.providers import OnText, Turn, TurnRequest
from booths.engines.knowledge import ExtractError, ocr
from booths.settings import SettingsStore

DAYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
MEDIA = {
    r"(?:pausa|para|quita|deten)(?: la (?:musica|cancion))?": "pause",
    r"(?:sigue|continua|reanuda)(?: (?:con )?la musica)?": "play",
    r"(?:siguiente|pasa|cambia)(?: (?:de |la )?cancion)?": "next",
    r"(?:la )?(?:cancion )?anterior": "previous",
    r"(?:sube|mas alto)(?: (?:el volumen|la musica))?": "louder",
    r"(?:baja|mas bajo)(?: (?:el volumen|la musica))?": "quieter",
    r"que (?:cancion )?(?:suena|esta sonando)": "what",
}
HELP = (
    "Ahora mismo voy sin modelo de IA, así que me limito a lo práctico: recordatorios («recuérdame llamar a Ana mañana "
    "a las 9»), alarmas, temporizadores, tareas, cálculos, el clima, tu agenda («¿qué tengo hoy?»), lo que ya "
    "hablamos («¿en qué quedamos con…?»), «recuerda que…», «busca … en mis notas» e «investiga …». Para conversar de verdad, conecta Gemini (gratis) u otro modelo en Ajustes."
)
WEATHER = re.compile(
    r"\b(clima|que tiempo (hace|va a hacer|hara)|va a llover|llovera|esta lloviendo|llueve|pronostico|que temperatura|"
    r"(hace|hara|va a hacer|va a estar) (mucho |mucha )?(frio|calor|viento)|paraguas)\b"
)
PAST = re.compile(
    r"\bque (?:quedamos|decidimos|dijimos|hablamos|platicamos|vimos|acordamos|me (?:dijiste|recomendaste|aconsejaste))"
    r"(?: ayer| la otra vez| el otro dia)?((?: (?:de|del|sobre|con|para|en|a)\b.*)?)$"
)
WHEN = re.compile(
    r"\b(?:(?P<rel>en (?P<n>\d+|un|una|media) (?P<unit>minutos?|horas?|dias?))"
    r"|(?:(?P<day>hoy|manana|pasado manana|(?:el |este |proximo )*(?:" + "|".join(DAYS) + r"))\s*(?:,)?\s*)?"
    r"a las? (?P<h>\d{1,2})(?::(?P<m>\d{2})| y (?P<frac>media|cuarto))?"
    r"(?: (?:de|por) la (?P<part>manana|tarde|noche)|\s*(?P<ampm>am|pm))?"
    r"|(?P<only>hoy|manana|pasado manana|(?:el |este |proximo )+(?:" + "|".join(DAYS) + r")))\b"
)


def parse_when(text: str, now: datetime) -> tuple[datetime, str] | None:
    """Extrae la fecha y devuelve también el texto sin ella. `now` en hora local del usuario."""
    flat = plain(text)
    if len(flat) != len(text):  # caracteres compuestos: se trabaja con la versión plana para no desalinear
        text = flat
    m = WHEN.search(flat)
    if not m:
        return None
    rest = re.sub(r"\s+", " ", f"{text[: m.start()]} {text[m.end() :]}").strip(" ,.")
    if m["rel"]:
        minutes = {"m": 1, "h": 60, "d": 1440}[m["unit"][0]]
        n = 0.5 if m["n"] == "media" else 1 if m["n"] in ("un", "una") else int(m["n"])
        return now + timedelta(minutes=minutes * n), rest
    day = m["day"] or m["only"]
    base, offset = now.replace(hour=9, minute=0, second=0, microsecond=0), 0
    if day:
        if day == "manana":
            offset = 1
        elif day == "pasado manana":
            offset = 2
        elif day != "hoy":
            offset = (DAYS.index(day.split()[-1]) - now.weekday()) % 7 or 7
    if m["h"]:
        h = int(m["h"])
        minute = int(m["m"] or {"media": 30, "cuarto": 15}.get(m["frac"] or "", 0))
        if (m["part"] in ("tarde", "noche") or m["ampm"] == "pm") and h < 12:
            h += 12
        if m["ampm"] == "am" and h == 12:
            h = 0
        if h > 23 or minute > 59:
            return None
        base = base.replace(hour=h, minute=minute)
        if not day and base <= now:
            # «a las 5» dicho a las 14:00 → 17:00 de hoy; si tampoco cabe, mañana.
            later = base + timedelta(hours=12)
            explicit = m["part"] or m["ampm"] or h >= 12
            return (later if not explicit and later > now else base + timedelta(days=1)), rest
    return base + timedelta(days=offset), rest


class LimitedProvider:
    name = "limitado"

    def __init__(self, settings: SettingsStore) -> None:
        self.settings = settings

    @staticmethod
    def instant(text: str) -> bool:
        """«Pausa», «siguiente», «sube el volumen»: no hay nada que pensar, así que no se espera a ningún modelo."""
        t = plain(text).strip("¿?¡!. ")
        return any(re.fullmatch(pattern, t) for pattern in MEDIA)

    async def turn(self, req: TurnRequest, on_text: OnText) -> Turn:
        last = req.messages[-1]["content"]
        blocks = last if isinstance(last, list) else [{"type": "text", "text": last}]
        results = [b for b in blocks if b["type"] == "tool_result"]
        if results:
            call = next(b for b in req.messages[-2]["content"] if b["type"] == "tool_use")
            return await self._say(self.render(call["name"], results[0]), on_text)
        images = [b for b in blocks if b["type"] == "image_file"]
        if images:
            try:
                text = await asyncio.to_thread(ocr, Path(images[0]["path"]))
                reply = f"Sin un modelo con visión solo puedo leer el texto de la imagen. Dice:\n\n{text}"
            except ExtractError as e:
                reply = f"No puedo interpretar la imagen sin un modelo con visión. {e}"
            return await self._say(reply, on_text)
        text = [b["text"] for b in blocks if b["type"] == "text"][-1]
        plan = self._plan(text.strip())
        if isinstance(plan, str):
            return await self._say(plan, on_text)
        name, args = plan
        if name not in {t["name"] for t in req.tools}:
            if not name.startswith("device_"):
                return await self._say(
                    "Con el teléfono bloqueado no toco tus cosas. Desbloquéalo y repítemelo.", on_text
                )
            return await self._say("Eso necesita la app del teléfono conectada. Desde aquí no puedo hacerlo.", on_text)
        return Turn([{"type": "tool_use", "id": "local_1", "name": name, "input": args}], "tools")

    @staticmethod
    async def _say(text: str, on_text: OnText) -> Turn:
        await on_text(text)
        return Turn([{"type": "text", "text": text}], "end")

    def _plan(self, text: str) -> tuple[str, dict[str, Any]] | str:
        t = plain(text).strip("¿?¡!. ")
        now = clock.now().astimezone(clock.zone(self.settings.current.timezone))
        if re.match(r"^(hola|buenas|buenos dias|que tal|hey)\b", t) and len(t) < 40:
            return "Aquí ando. Dime qué toca."
        if re.search(r"\bque hora es\b|\bque dia es\b", t):
            return f"Son las {now:%H:%M}, {DAYS[now.weekday()].replace('miercoles', 'miércoles').replace('sabado', 'sábado')} {now.day}/{now.month}/{now.year}."
        if m := re.match(r"^(?:recuerda|no olvides|acuerdate de|memoriza) que (.+)", t):
            content = text[-len(m[1]) :] if len(plain(text)) == len(text) else m[1]
            content = content.strip("¿?¡!. ")
            return "memory_save", {"kind": "dato", "subject": " ".join(content.split()[:5]), "content": content}
        if re.search(r"\b(recuerdame|avisame|recordatorio)\b", t):
            found = parse_when(text, now)
            if not found:
                return "¿Para cuándo? Dime algo como «mañana a las 9» o «en 20 minutos»."
            when, rest = found
            rest = re.sub(r"(?i)^.*?\b(recu[eé]rdame|av[ií]same|recordatorio)\b( para| de| que)?\s*", "", rest).strip()
            return "reminder_add", {"text": rest or "Recordatorio", "at": when.strftime("%Y-%m-%dT%H:%M")}
        if "temporizador" in t or re.match(r"^cuenta atras", t):
            m2 = re.search(r"(\d+)\s*(segundo|minuto|hora)", t)
            if not m2:
                return "¿De cuánto tiempo? Por ejemplo, «temporizador de 10 minutos»."
            return "device_timer", {"seconds": int(m2[1]) * {"s": 1, "m": 60, "h": 3600}[m2[2][0]]}
        if WEATHER.search(t):
            where = re.search(
                r"\b(?:en|de) (?!la\b|el\b|este\b|hoy\b)([a-z .'-]+?)(?= (?:hoy|manana|pasado|ahora|el|este|para)\b|$)",
                t,
            )
            args: dict[str, Any] = {"place": where[1] if where else ""}
            if (at := parse_when(text, now)) and at[0].date() != now.date():
                args["day"] = at[0].strftime("%Y-%m-%d")
            return "weather", args
        if m := PAST.search(t):
            return "chat_search", {"query": m[1].strip()}
        if re.search(r"\b(alarma|despiertame)\b", t):
            found = parse_when(text, now)
            if not found:
                return "¿A qué hora la alarma?"
            return "device_alarm", {"hour": found[0].hour, "minute": found[0].minute}
        if m := re.match(r"^(?:pon|ponme|reproduce|toca)\s+(?:la cancion |musica de |una cancion de |a )?(.+)", t):
            query, _, app = m[1].rpartition(" en ")
            return "device_media_play", {"query": (query or app)[:200], "app": app[:60] if query else ""}
        for pattern, action in MEDIA.items():
            if re.fullmatch(pattern, t):
                return "device_media_control", {"action": action}
        if m := re.match(r"^(?:como llego a|llevame a|navega a|ruta a)\s+(.+)", t):
            return "device_map", {"query": m[1], "navigate": True}
        if m := re.match(r"^(?:crea|agrega|anade|apunta|nueva)\s+(?:una\s+|la\s+)?tarea:?\s*(?:de\s+)?(.+)", t):
            title = text.strip("¿?¡!. ")[-len(m[1]) :] if len(plain(text)) == len(text) else m[1]
            return "task_create", {"title": title}
        if re.search(r"\b(mis tareas|tareas pendientes|que tareas)\b", t):
            return "task_list", {}
        if re.search(r"\bmis proyectos\b|\bque proyectos\b", t):
            return "project_list", {}
        if re.search(r"\bque tengo\b.*\bhoy\b|\bresumen del dia\b|\bmi dia\b|\bmi agenda\b", t):
            return "daily_briefing", {}
        if re.search(r"\bmis recordatorios\b|\bque recordatorios\b", t):
            return "reminder_list", {}
        if m := re.match(r"^(?:investiga|busca informacion sobre|que es|quien es|quien fue)\s+(?:sobre\s+)?(.+)", t):
            return "research_search", {"query": m[1], "scope": "general"}
        if m := re.match(r"^busca\s+(.+?)\s+en (?:mis )?(?:notas|documentos|conocimiento|biblioteca)", t):
            return "knowledge_search", {"query": m[1]}
        if m := re.match(r"^(?:que (?:sabes|recuerdas) (?:de|sobre)|que te dije (?:de|sobre))\s+(.+)", t):
            return "memory_search", {"query": m[1]}
        if m := re.search(r"([\d.]+)\s*(?:%|por ciento) de ([\d.]+)", t):
            return "calculate", {"expression": f"{m[1]}/100*{m[2]}"}
        expr = re.sub(r"^(cuanto es|cuanto son|calcula|calcular)\s+", "", t)
        expr = re.sub(r"\s+por\s+", "*", expr)
        expr = re.sub(r"\s+entre\s+", "/", expr).replace(" mas ", "+").replace(" menos ", "-")
        if re.fullmatch(r"[\d\s.+\-*/^()%a-z]+", expr) and re.search(r"\d", expr) and re.search(r"[+\-*/^(]", expr):
            words = set(re.findall(r"[a-z]+", expr))
            if words <= {"sqrt", "sin", "cos", "tan", "log", "ln", "exp", "pi", "e"}:
                return "calculate", {"expression": expr}
        return HELP

    @staticmethod
    def render(tool: str, result: dict[str, Any]) -> str:
        raw = result["content"]
        if result.get("is_error"):
            return f"No ha salido. {raw}"
        raw = re.sub(r"^<contenido_externo[^>]*>\n|\n</contenido_externo>$", "", raw)
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            return str(raw)
        if tool.startswith("device_"):
            return str(d.get("detail") or "Hecho.")
        if tool == "calculate":
            return f"{d['result']}."
        if tool == "reminder_add":
            return f"Hecho. Te aviso el {d['due_at']}: {d['text']}."
        if tool == "memory_save":
            clash = "; ".join(c["content"] for c in d["possible_contradictions"])
            return "Apuntado." + (f" Ojo, esto podría chocar con lo que ya tenía: {clash}." if clash else "")
        if tool == "task_create":
            return f"Tarea creada: {d['title']}."
        if tool == "task_list":
            return "\n".join(f"- {t['title']}" for t in d) if d else "No tienes tareas abiertas. Raro, pero bien."
        if tool == "project_list":
            return "\n".join(f"- {p['title']}: {p['progress']} %" for p in d) if d else "No hay proyectos todavía."
        if tool == "reminder_list":
            return "\n".join(f"- {r['due_at']}: {r['text']}" for r in d) if d else "Ningún recordatorio activo."
        if tool == "daily_briefing":
            parts = [f"- {e['starts_at'][-5:]} {e['title']}" for e in d["events"]]
            parts += [f"- Aviso {r['due_at']}: {r['text']}" for r in d["reminders"]]
            parts += [f"- Tarea: {t['title']}" for t in d["next_tasks"]]
            if d["pending_approvals"]:
                parts.append(f"- {d['pending_approvals']} permiso(s) esperando tu respuesta")
            return "Esto es lo que hay:\n" + "\n".join(parts) if parts else "Nada en la agenda. El día es tuyo."
        if tool == "research_search":
            rows = [f"- {r['title']} ({r['publisher']}): {' '.join(r['snippet'].split())[:220]}\n  {r['url']}"
                    for r in d["results"][:5]]  # fmt: skip
            return "Esto encontré, sin analizar:\n" + "\n".join(rows) if rows else "No encontré nada con eso."
        if tool == "knowledge_search":
            rows = [f"- {r['title']}: {' '.join(r['text'].split())[:220]}" for r in d[:4]]
            return "\n".join(rows) if rows else "No hay nada sobre eso en tu biblioteca."
        if tool == "weather":
            now, today = d.get("now"), d["days"][0]
            parts = [f"{d['place']}."]
            if now:
                parts.append(
                    f"Ahora {now['temp_c']} {'grado' if abs(now['temp_c'] or 0) == 1 else 'grados'}, {now['sky']}."
                )
            parts.append(f"{'Hoy' if now else 'Ese día'}, {today['sky']}, de {today['min_c']} a {today['max_c']} grados, con "
                         f"{today['rain_chance'] or 0} % de probabilidad de lluvia.")  # fmt: skip
            if wet := d["likely_rain_hours"]:
                parts.append(f"Lo más probable, a partir de las {wet[0]}.")
            return " ".join([*parts, "Datos de Open-Meteo."])
        if tool == "chat_search":
            rows = [
                f"- {x['date']}. Tú: «{x['user']}»" + (f" Yo: «{x['booths']}»" if x["booths"] else "") for x in d[:3]
            ]
            return (
                "Esto fue lo que hablamos:\n" + "\n".join(rows) if rows else "No encuentro que hayamos hablado de eso."
            )
        if tool == "memory_search":
            return "\n".join(f"- {m['content']}" for m in d) if d else "No tengo nada guardado sobre eso."
        return "Hecho."
