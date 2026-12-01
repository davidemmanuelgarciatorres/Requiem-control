"""Toda ruta confirma su transacción ANTES de enviar la respuesta.

Con `Depends(get_db)` (alcance "request"), FastAPI ejecuta el commit después de responder: el cliente podía recibir
201 y su siguiente petición no encontrar la sesión recién creada (401), o recibir «guardado» de un commit que luego
falló. Por eso todas las rutas usan `Depends(get_db, scope="function")`, y con el mismo alcance (si se mezclaran,
una petición abriría dos transacciones).
"""

from collections.abc import Iterable, Iterator

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from app.db import get_db
from app.main import app


def _walk(d: Dependant) -> Iterator[Dependant]:
    yield d
    for sub in d.dependencies:
        yield from _walk(sub)


def _routes(routes: Iterable[object]) -> Iterator[APIRoute]:
    """Las rutas de la aplicación, también las de los routers incluidos."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from _routes(inner.routes)


def test_every_route_commits_before_sending_the_response():
    uses = 0
    for route in _routes(app.routes):
        for d in _walk(route.dependant):
            if d.call is get_db:
                uses += 1
                assert d.scope == "function", f"{sorted(route.methods)} {route.path}"
    assert uses > 100  # la prueba de verdad recorrió las rutas
