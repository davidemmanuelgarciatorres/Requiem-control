"""Investigación con fuentes gratuitas: la web (Tavily, con o sin clave), Wikipedia, Crossref, arXiv y, si el usuario lo
aloja, SearXNG.

El código —no el modelo— comprueba que cada fuente citada se leyó y que la cita textual aparece en ella.
"""

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlencode, urlsplit

from defusedxml import ElementTree

from booths import clock
from booths.core.costs import Costs
from booths.core.intent import plain
from booths.db import DB, Row, dumps, new_id
from booths.engines.knowledge import ExtractError, extract, html_text, tidy
from booths.net import FetchError, Page, Unreadable, fetch
from booths.settings import SettingsStore

ClaimType = Literal["hecho", "inferencia", "hipotesis"]
Fetcher = Callable[[str], Awaitable[Page]]


def credibility(url: str) -> Row:
    """Heurística transparente según el tipo de sitio. Orienta; no certifica que el contenido sea cierto."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    rules: list[tuple[str, str, str]] = [
        (r"(^|\.)(gov|gob|mil|europa|int)(\.[a-z]{2})?$|\.europa\.eu$", "alta", "Organismo oficial"),
        (r"(^|\.)(doi\.org|nature\.com|science\.org|ieee\.org|acm\.org|pubmed\.ncbi\.nlm\.nih\.gov)$", "alta",
         "Publicación académica revisada o su registro"),
        (r"(^|\.)edu(\.[a-z]{2})?$|\.ac\.[a-z]{2}$", "alta", "Universidad o centro académico"),
        (r"(^|\.)arxiv\.org$", "media", "Preprint: todavía sin revisión por pares"),
        (r"(^|\.)wikipedia\.org$", "media", "Enciclopedia colaborativa: útil para orientarse, conviene ir a sus fuentes"),
        (r"^(docs|developer|developers|support)\.|(^|\.)(w3\.org|ietf\.org|iso\.org|python\.org|kernel\.org)$", "alta",
         "Documentación o norma original"),
        (r"(^|\.)(medium\.com|substack\.com|blogspot\.com|wordpress\.com|reddit\.com|quora\.com|x\.com|facebook\.com|"
         r"tiktok\.com|youtube\.com)$", "baja", "Contenido personal o de usuarios, sin revisión"),
    ]  # fmt: skip
    for pattern, level, why in rules:
        if re.search(pattern, host):
            return {"level": level, "why": why}
    return {"level": "sin clasificar", "why": "Sitio no clasificado: contrasta con otra fuente"}


def _norm(text: str) -> str:
    return " ".join(re.findall(r"\w+", plain(text)))


class Research:
    def __init__(
        self, db: DB, costs: Costs, settings: SettingsStore, tmp: Path, fetcher: Fetcher = fetch, *,
        web_url: str, web_key: Callable[[], str | None],
    ) -> None:  # fmt: skip
        self.db = db
        self.costs = costs
        self.settings = settings
        self.tmp = tmp
        self.fetcher = fetcher
        self.web_url, self.web_key = web_url, web_key
        self._web_rest, self._web_why = 0.0, ""
        self._found: set[str] = set()

    # --- búsqueda ---
    async def _tavily(self, path: str, body: Row) -> Row:
        """Tavily permite buscar y leer páginas sin registrarse, con un límite que no publica. Con clave gratuita, más."""
        import httpx2

        if time.monotonic() < self._web_rest:
            raise FetchError(self._web_why)
        key = self.web_key()
        who = {"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"}
        try:
            async with httpx2.AsyncClient(timeout=httpx2.Timeout(12.0, connect=6.0)) as c:
                r = await c.post(f"{self.web_url}/{path}", json=body, headers=who)
            data = r.json() if r.status_code < 500 else {}
        except (httpx2.HTTPError, ValueError) as e:
            raise FetchError("el buscador web no contesta") from e
        if r.status_code == 200 and isinstance(data, dict):
            return data
        if r.status_code == 401 and key:
            raise FetchError("la clave de Tavily no es válida")
        if r.status_code in (401, 403, 429, 432, 433):
            error = data.get("error") if isinstance(data, dict) else None
            asked = [
                r.headers.get("retry-after"),
                error.get("retry_after_seconds") if isinstance(error, dict) else None,
            ]
            waits = [float(str(x)) for x in asked if str(x).isdigit()]
            self._web_rest = time.monotonic() + min(max(waits, default=600.0), 6 * 3600)
            self._web_why = (
                "se llegó al límite de búsquedas de tu clave de Tavily" if key else
                "sin registrarse, el buscador limita cada conexión a internet, y esta ya llegó. Con una clave gratuita de "
                "tavily.com, pegada en Sistemas o Ajustes, no depende de eso"
            )  # fmt: skip
            raise FetchError(self._web_why)
        raise FetchError(f"el buscador web respondió {r.status_code}")

    def wake(self) -> None:
        """Hay clave nueva: vale la pena volver a probar ya."""
        self._web_rest = 0.0

    async def _web(self, query: str) -> list[Row]:
        data = await self._tavily("search", {"query": query[:380], "search_depth": "basic", "max_results": 6})
        rows = [
            {"title": str(x.get("title") or x["url"]), "url": x["url"], "publisher": urlsplit(x["url"]).hostname or "",
             "snippet": " ".join(str(x.get("content") or "").split())[:900]}
            for x in data.get("results") or [] if str(x.get("url", "")).startswith(("http://", "https://"))
        ]  # fmt: skip
        self._found |= {str(r["url"]) for r in rows}
        return rows

    async def _json(self, url: str) -> Any:
        page = await self.fetcher(url)
        try:
            return json.loads(page.data)
        except ValueError as e:
            raise FetchError("Respuesta ilegible del buscador.") from e

    async def _wikipedia(self, query: str, lang: str) -> list[Row]:
        params = urlencode({
            "action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": 3,
            "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": 3, "exchars": 500,
        })  # fmt: skip
        data = await self._json(f"https://{lang}.wikipedia.org/w/api.php?{params}")
        pages = sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        return [
            {
                "title": p["title"], "publisher": f"Wikipedia ({lang})", "snippet": p.get("extract", ""),
                "url": f"https://{lang}.wikipedia.org/wiki/{quote(p['title'].replace(' ', '_'))}",
            }
            for p in pages
        ]  # fmt: skip

    async def _crossref(self, query: str) -> list[Row]:
        params = urlencode({"query": query, "rows": 5, "select": "title,author,DOI,issued,abstract,container-title"})
        data = await self._json(f"https://api.crossref.org/works?{params}")
        out = []
        for w in data["message"]["items"]:
            authors = [f"{a.get('family', '')}, {a.get('given', '')}".strip(", ") for a in w.get("author", [])]
            year = ((w.get("issued") or {}).get("date-parts") or [[None]])[0][0]
            out.append({
                "title": " ".join(w.get("title") or ["(sin título)"]), "url": f"https://doi.org/{w['DOI']}",
                "publisher": " ".join(w.get("container-title") or []) or "Crossref",
                "author": "; ".join(authors[:6]), "year": str(year) if year else None,
                "snippet": html_text(w.get("abstract", ""))[1][:700],
            })  # fmt: skip
        return out

    async def _arxiv(self, query: str) -> list[Row]:
        params = urlencode({"search_query": f"all:{query}", "max_results": 5, "sortBy": "relevance"})
        page = await self.fetcher(f"https://export.arxiv.org/api/query?{params}")
        try:
            root = ElementTree.fromstring(page.data)
        except ElementTree.ParseError as e:
            raise FetchError("Respuesta ilegible de arXiv.") from e
        a = "{http://www.w3.org/2005/Atom}"
        return [
            {
                "title": " ".join((e.findtext(f"{a}title") or "").split()), "publisher": "arXiv",
                "url": (e.findtext(f"{a}id") or "").replace("http://", "https://"),
                "author": "; ".join(n.text or "" for n in e.iter(f"{a}name")),
                "year": (e.findtext(f"{a}published") or "")[:4], "snippet": tidy(e.findtext(f"{a}summary") or "")[:700],
            }
            for e in root.iter(f"{a}entry")
        ]  # fmt: skip

    async def _searxng(self, query: str) -> list[Row]:
        import httpx2

        # Dirección configurada por el usuario (suele ser local): no pasa por el filtro de red privada.
        try:
            async with httpx2.AsyncClient(timeout=15.0) as c:
                r = await c.get(f"{self.settings.current.searxng_url}/search", params={"q": query, "format": "json"})
                r.raise_for_status()
                results = r.json()["results"][:8]
        except (httpx2.HTTPError, ValueError, KeyError) as e:
            raise FetchError("SearXNG no responde (¿tiene activado el formato JSON?).") from e
        return [
            {"title": x.get("title", ""), "url": x["url"], "publisher": urlsplit(x["url"]).hostname or "",
             "snippet": x.get("content", "")}
            for x in results if x.get("url")
        ]  # fmt: skip

    async def search(self, query: str, scope: str = "general") -> Row:
        key = self.costs.key("search", query.strip().lower(), scope, self.settings.current.searxng_url)
        if hit := self.costs.cached(key):
            return {**hit, "cached": True}
        jobs: dict[str, Awaitable[list[Row]]] = {}
        if self.settings.current.searxng_url:
            jobs["SearXNG"] = self._searxng(query)
        if scope == "general":
            jobs["Web"] = self._web(query)
        if scope in ("general", "enciclopedia"):
            jobs["Wikipedia (es)"] = self._wikipedia(query, "es")
            jobs["Wikipedia (en)"] = self._wikipedia(query, "en")
        if scope == "academico":
            jobs["Crossref"] = self._crossref(query)
            jobs["arXiv"] = self._arxiv(query)
        results: list[Row] = []
        failures: list[Row] = []
        seen: set[str] = set()

        async def gather(jobs: dict[str, Awaitable[list[Row]]]) -> None:
            for name, r in zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True), strict=True):
                if isinstance(r, BaseException):
                    failures.append({"source": name, "error": str(r) or type(r).__name__})
                    continue
                for item in r:
                    if item["url"] not in seen:
                        seen.add(item["url"])
                        results.append({**item, "credibility": credibility(item["url"])})

        await gather(jobs)
        if scope == "general" and any(f["source"] == "Web" for f in failures):
            await gather({"Crossref": self._crossref(query)})  # sin la web, al menos lo académico
        if not results and failures:
            raise FetchError(
                "Ningún buscador respondió: " + "; ".join(f"{f['source']}: {f['error']}" for f in failures)
            )
        out = {"query": query, "results": results, "failures": failures}
        if not failures:
            self.costs.store(key, out, hours=24)
        return out

    # --- lectura ---
    async def read(self, url: str) -> Row:
        """Texto completo de una página o PDF público."""
        key = self.costs.key("read", url)
        if hit := self.costs.cached(key):
            return {**hit, "cached": True}
        wiki = re.fullmatch(r"https://([a-z-]+)\.(?:m\.)?wikipedia\.org/wiki/([^?#]+)", url)
        if wiki:
            params = urlencode({"action": "query", "format": "json", "prop": "extracts", "explaintext": 1,
                                "redirects": 1, "titles": unquote(wiki[2])})  # fmt: skip
            data = await self._json(f"https://{wiki[1]}.wikipedia.org/w/api.php?{params}")
            p: Row = next(iter((data.get("query") or {}).get("pages", {}).values()), {})
            title, text, final = p.get("title", ""), tidy(p.get("extract", "")), url
            if len(text) < 40:
                raise FetchError("Wikipedia no tiene texto en esa página.")
        else:
            try:
                final, title, text = await self._page(url)
            except Unreadable as e:
                final, title, text = url, "", await self._through_web(url, e)
        out = {"url": final, "title": title or urlsplit(final).hostname, "text": text[:400_000]}
        self.costs.store(key, out, hours=24)
        return out

    async def _page(self, url: str) -> tuple[str, str, str]:
        page = await self.fetcher(url)
        if page.mime == "application/pdf":
            try:
                text = await asyncio.to_thread(extract, "pagina.pdf", page.data, self.tmp)
            except ExtractError as e:
                raise FetchError(str(e)) from e
            title = urlsplit(page.url).path.rsplit("/", 1)[-1]
        else:
            raw = page.data.decode(page.charset, errors="replace")
            title, text = html_text(raw) if "html" in page.mime else ("", tidy(raw))
        if len(text) < 40:
            raise Unreadable("La página no tiene texto legible (quizá necesita JavaScript o iniciar sesión).")
        return page.url, title, text

    async def _through_web(self, url: str, problem: FetchError) -> str:
        """Lo que no se deja leer desde aquí se le pide al buscador, solo si fue él quien dio esa dirección: un enlace
        privado del usuario no se le enseña a nadie."""
        if url not in self._found:
            raise problem
        try:
            results = (await self._tavily("extract", {"urls": [url]})).get("results") or []
        except FetchError:
            raise problem from None
        text = tidy(str(results[0].get("raw_content") or "")) if results else ""
        if len(text) < 40:
            raise problem
        return text

    # --- expedientes ---
    def open(self, title: str, question: str) -> Row:
        t = clock.iso()
        row = {"id": new_id(), "title": title, "question": question, "report": None, "version": 0, "history": "[]",
               "created_at": t, "updated_at": t}  # fmt: skip
        self.db.insert("research", row)
        return row

    def add_source(self, research_id: str, page: Row, meta: Row | None = None) -> int:
        """Guarda la fuente leída con su fecha de consulta. Devuelve su número para citarla."""
        if not self.db.one("SELECT 1 FROM research WHERE id=?", research_id):
            raise KeyError(research_id)
        meta = meta or {}
        with self.db.tx():
            old = self.db.one("SELECT id, n FROM sources WHERE research_id=? AND url=?", research_id, page["url"])
            if old:
                self.db.update("sources", old["id"], {"text": page["text"], "accessed_at": clock.iso()})
                return int(old["n"])
            n = int(self.db.value("SELECT COALESCE(MAX(n),0)+1 FROM sources WHERE research_id=?", research_id))
            self.db.insert("sources", {
                "id": new_id(), "research_id": research_id, "n": n, "url": page["url"], "title": page["title"],
                "publisher": meta.get("publisher") or urlsplit(page["url"]).hostname or "",
                "author": meta.get("author"), "year": meta.get("year"), "accessed_at": clock.iso(),
                "text": page["text"], "full_text": int(meta.get("full_text", True)),
                "credibility": dumps(credibility(page["url"])),
            })  # fmt: skip
        return n

    def save_report(
        self, research_id: str, *, summary: str, claims: list[Row], contradictions: list[str], uncertainties: list[str]
    ) -> Row:
        row = self.db.one("SELECT * FROM research WHERE id=?", research_id)
        if not row:
            raise KeyError(research_id)
        texts = {s["n"]: _norm(s["text"]) for s in
                 self.db.all("SELECT n, text FROM sources WHERE research_id=?", research_id)}  # fmt: skip
        problems, checked = [], []
        for i, c in enumerate(claims, 1):
            missing = [n for n in c["sources"] if n not in texts]
            valid = [n for n in c["sources"] if n in texts]
            quote_ = _norm(c.get("quote") or "")
            found = bool(len(quote_) >= 12 and any(quote_ in texts[n] for n in valid))
            if missing:
                problems.append(f"Afirmación {i}: cita fuentes que no se leyeron ({missing}); se retiraron.")
            if c["type"] == "hecho" and not found:
                problems.append(f"Afirmación {i}: su cita textual no aparece en las fuentes; queda «sin verificar».")
            checked.append({**c, "sources": valid, "verified": found})
        report = {
            "summary": summary, "claims": checked, "contradictions": contradictions, "uncertainties": uncertainties,
            "created_at": clock.iso(),
        }  # fmt: skip
        history = json.loads(row["history"])
        if row["report"]:
            history.append({"version": row["version"], "report": json.loads(row["report"])})
        self.db.update("research", research_id, {
            "report": dumps(report), "version": row["version"] + 1, "history": dumps(history[-10:]),
            "updated_at": clock.iso(),
        })  # fmt: skip
        return {"version": row["version"] + 1, "problems": problems, "verified": sum(c["verified"] for c in checked)}

    def all(self) -> list[Row]:
        return self.db.all(
            "SELECT r.id, r.title, r.question, r.version, r.created_at, r.updated_at, "
            "(SELECT COUNT(*) FROM sources s WHERE s.research_id=r.id) AS sources FROM research r ORDER BY updated_at DESC"
        )

    def get(self, id_: str) -> Row | None:
        r = self.db.one("SELECT * FROM research WHERE id=?", id_)
        if not r:
            return None
        sources = self.db.all(
            "SELECT n, url, title, publisher, author, year, accessed_at, full_text, credibility, length(text) AS chars "
            "FROM sources WHERE research_id=? ORDER BY n", id_,
        )  # fmt: skip
        for s in sources:
            s["credibility"] = json.loads(s["credibility"])
        return {
            **r, "report": json.loads(r["report"]) if r["report"] else None, "history": json.loads(r["history"]),
            "sources": sources, "bibliography": [self._reference(s) for s in sources],
        }  # fmt: skip

    @staticmethod
    def _reference(s: Row) -> str:
        who = s["author"] or s["publisher"]
        where = f" {s['publisher']}." if s["author"] else ""
        return f"[{s['n']}] {who} ({s['year'] or 's. f.'}). {s['title']}.{where} {s['url']} (consultado {s['accessed_at'][:10]})"

    def delete(self, id_: str) -> bool:
        return self.db.run("DELETE FROM research WHERE id=?", id_) > 0

    def markdown(self, id_: str) -> str | None:
        r = self.get(id_)
        if not r:
            return None
        out = [f"# {r['title']}", "", f"**Pregunta:** {r['question']}", ""]
        rep = r["report"]
        if rep:
            out += [f"_Versión {r['version']} · {rep['created_at'][:10]}_", "", rep["summary"], ""]
            for kind, label in (("hecho", "Hechos"), ("inferencia", "Inferencias"), ("hipotesis", "Hipótesis")):
                items = [c for c in rep["claims"] if c["type"] == kind]
                if items:
                    out += [f"## {label}", ""]
                for c in items:
                    refs = "".join(f"[{n}]" for n in c["sources"])
                    flag = " _(sin verificar)_" if kind == "hecho" and not c["verified"] else ""
                    out.append(f"- {c['text']} {refs}{flag}")
                if items:
                    out.append("")
            for key, label in (("contradictions", "Contradicciones"), ("uncertainties", "Incertidumbres")):
                if rep[key]:
                    out += [f"## {label}", "", *[f"- {x}" for x in rep[key]], ""]
        else:
            out += ["_Todavía no hay informe._", ""]
        return "\n".join([*out, "## Fuentes", "", *[f"- {b}" for b in r["bibliography"]], ""])
