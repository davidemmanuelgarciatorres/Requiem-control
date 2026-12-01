"""Acceso a base de datos y contexto de inquilino (tenant).

Cada petición corre en UNA transacción. Antes de consultar datos se fijan,
con alcance de transacción (`set_config(..., true)`), el usuario y la
organización activa. Las políticas RLS de PostgreSQL leen esos valores, de
modo que aunque una consulta olvide filtrar por organización, la base de
datos no devuelve filas de otra organización.
"""

from collections.abc import Iterator
from functools import lru_cache
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, future=True)


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


@lru_cache
def side_session_factory() -> sessionmaker[Session]:
    """Sesiones con su PROPIO grupo de conexiones, para escrituras cortas que deben quedar guardadas aunque la
    petición falle (límites de intentos). Si usaran el mismo grupo que las peticiones, una ráfaga de peticiones
    que ya tienen su conexión podría agotarlo esperando una segunda, y todas se bloquearían entre sí."""
    engine = create_engine(
        get_settings().database_url, pool_pre_ping=True, future=True, pool_size=2, max_overflow=8, pool_timeout=10
    )
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependencia de FastAPI: una sesión/transacción por petición.

    Se declara SIEMPRE como `Depends(get_db, scope="function")`: así el commit ocurre antes de enviar la respuesta.
    Con el alcance predeterminado ("request"), FastAPI confirma DESPUÉS de responder: el cliente podía recibir
    «creado» o «guardado» y su siguiente petición no encontrar los datos (o un commit fallido quedar como éxito).
    Una prueba (`tests/test_db_scope.py`) revisa todas las rutas. Todas deben usar el mismo alcance: FastAPI separa
    la caché de dependencias por alcance y, con alcances mezclados, una petición abriría dos transacciones.
    """
    db = _session_factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def set_tenant_context(db: Session, *, user_id: UUID | None, org_id: UUID | None) -> None:
    """Fija el contexto RLS para la transacción actual."""
    db.execute(
        text("SELECT set_config('app.current_user_id', :u, true), set_config('app.current_org_id', :o, true)"),
        {"u": str(user_id) if user_id else "", "o": str(org_id) if org_id else ""},
    )
