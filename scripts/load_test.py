"""Prueba de carga sencilla de la API de REQUIEM CONTROL.

ÚSALA SOLO CONTRA UNA COPIA DE PRUEBA: crea cuentas y organizaciones de prueba con datos de ejemplo.
Para que los límites de intentos no frenen la prueba (todo sale de una sola IP), el servidor de prueba debe
arrancar con LOGIN_RATE_LIMIT alto (p. ej. 100000).

Uso (desde la carpeta backend, con su entorno de Python):
    .venv/bin/python ../scripts/load_test.py --base http://127.0.0.1:8100 --orgs 20 --users 50 --seconds 60

Mide, por ruta: peticiones, errores y tiempos de respuesta (mediana, p95, p99, máximo), y el total por segundo.
"""

import argparse
import asyncio
import random
import time
import uuid
from collections import defaultdict

import httpx

PASSWORD = "carga-de-prueba-123"  # noqa: S105 — cuenta de prueba desechable
# Lecturas típicas de una persona usando la app (peso = qué tan seguido se abre cada pantalla).
READS = [
    ("/api/auth/me", 3),
    ("/api/dashboard/summary", 3),
    ("/api/datasets", 2),
    ("/api/reality/model", 2),
    ("/api/organizations/current/subscription", 2),
    ("/api/finance/overview", 1),
    ("/api/automations", 1),
    ("/api/simulations", 1),
]


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, round(p / 100 * (len(s) - 1)))]


async def make_account(base: str, kind: str) -> tuple[dict[str, str], str]:
    """Registra una organización con datos de ejemplo. Devuelve (cookies, token CSRF)."""
    async with httpx.AsyncClient(base_url=base, timeout=120) as c:
        email = f"carga-{uuid.uuid4().hex[:10]}@example.com"
        body = {"email": email, "password": PASSWORD, "full_name": "Carga", "organization_name": f"Carga {email[6:12]}"}
        r = await c.post("/api/auth/register", json=body)
        r.raise_for_status()
        csrf = r.json()["csrf_token"]
        s = await c.post("/api/datasets/samples", json={"kind": kind}, headers={"X-CSRF-Token": csrf})
        s.raise_for_status()
        return dict(c.cookies), csrf


async def user_loop(
    base: str, cookies: dict[str, str], deadline: float, stats: dict[str, list], errors: dict[str, int]
) -> None:
    paths = [p for p, w in READS for _ in range(w)]
    async with (
        httpx.AsyncClient(base_url=base, timeout=60, cookies=cookies) as c,
        httpx.AsyncClient(base_url=base, timeout=60) as anon,
    ):
        n = 0
        while time.monotonic() < deadline:
            n += 1
            if n % 10 == 0:  # de vez en cuando, una visita anónima a la página pública
                visit = {"path": "/", "referrer": ""}
                path, req = "POST /api/metrics/visit", anon.post("/api/metrics/visit", json=visit)
            else:
                p = random.choice(paths)  # noqa: S311 — reparto de carga, no criptografía
                path, req = f"GET {p}", c.get(p)
            t0 = time.perf_counter()
            try:
                r = await req
                ok = r.status_code < 400
            except httpx.HTTPError:
                ok = False
            stats[path].append((time.perf_counter() - t0) * 1000)
            if not ok:
                errors[path] += 1


async def logins(base: str, n: int) -> list[float]:
    """Inicios de sesión simultáneos, cada uno con su cuenta (Argon2 es lento a propósito: protege las contraseñas).
    Varias cuentas porque una sola cuenta tiene un tope de intentos seguidos (protección contra adivinanzas)."""
    emails = [f"carga-login-{uuid.uuid4().hex[:8]}@example.com" for _ in range(n)]

    async def register(email: str) -> None:
        async with httpx.AsyncClient(base_url=base, timeout=120) as c:
            r = await c.post(
                "/api/auth/register",
                json={"email": email, "password": PASSWORD, "full_name": "Carga", "organization_name": "Carga login"},
            )
            r.raise_for_status()

    for i in range(0, n, 10):
        await asyncio.gather(*(register(e) for e in emails[i : i + 10]))

    async def one(email: str) -> float:
        async with httpx.AsyncClient(base_url=base, timeout=120) as c:
            t0 = time.perf_counter()
            r = await c.post("/api/auth/login", json={"email": email, "password": PASSWORD})
            r.raise_for_status()
            return (time.perf_counter() - t0) * 1000

    return list(await asyncio.gather(*(one(e) for e in emails)))


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8100")
    ap.add_argument("--orgs", type=int, default=20)
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--logins", type=int, default=20)
    a = ap.parse_args()

    t0 = time.perf_counter()
    kinds = ["store", "restaurant", "hardware"]
    accounts = []
    for i in range(0, a.orgs, 5):  # de 5 en 5 para no saturar la preparación
        accounts += await asyncio.gather(*(make_account(a.base, kinds[(i + j) % 3]) for j in range(min(5, a.orgs - i))))
    print(f"Preparación: {a.orgs} organizaciones con datos de ejemplo en {time.perf_counter() - t0:.1f} s")

    stats: dict[str, list] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    deadline = time.monotonic() + a.seconds
    start = time.perf_counter()
    loops = (user_loop(a.base, accounts[i % len(accounts)][0], deadline, stats, errors) for i in range(a.users))
    await asyncio.gather(*loops)
    elapsed = time.perf_counter() - start
    total = sum(len(v) for v in stats.values())
    total_err = sum(errors.values())
    print(
        f"\n{a.users} personas simultáneas durante {elapsed:.0f} s: {total} peticiones, "
        f"{total / elapsed:.1f} por segundo, {total_err} errores ({100 * total_err / max(1, total):.2f} %)\n"
    )
    print(f"{'ruta':48} {'n':>6} {'err':>4} {'mediana':>8} {'p95':>8} {'p99':>8} {'máx':>8}  (ms)")
    for path in sorted(stats, key=lambda k: -pct(stats[k], 95)):
        v = stats[path]
        times = f"{pct(v, 50):8.0f} {pct(v, 95):8.0f} {pct(v, 99):8.0f} {max(v):8.0f}"
        print(f"{path:48} {len(v):6} {errors[path]:4} {times}")
    if a.logins:
        lt = await logins(a.base, a.logins)
        summary = f"mediana {pct(lt, 50):.0f} ms, p95 {pct(lt, 95):.0f} ms, máx {max(lt):.0f} ms"
        print(f"\n{a.logins} inicios de sesión simultáneos: {summary}")


if __name__ == "__main__":
    asyncio.run(main())
