"""Conteo anónimo de visitas a las páginas públicas: sin cookies, sin IPs, sin identificadores.
Solo se guarda por día cuántas visitas tuvo cada página y de qué sitio llegaron (dominio)."""

import re
from datetime import UTC, datetime
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import client_ip
from app.db import get_db
from app.security.rate_limit import RateLimiter

router = APIRouter(prefix="/api/metrics", tags=["metrics"])
PATHS = {"/", "/privacy", "/terms", "/login", "/register", "/forgot-password"}
visit_limiter = RateLimiter(60, 60)
HOST = re.compile(r"^[a-z0-9.-]{1,120}$")  # solo dominios; cualquier otra cosa no se guarda


class VisitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(max_length=200)
    referrer: str = Field(default="", max_length=500)


@router.post("/visit", status_code=204)
def visit(body: VisitIn, request: Request, db: Session = Depends(get_db, scope="function")) -> None:
    if not visit_limiter.hit(f"visit:{client_ip(request) or '?'}"):  # la IP solo se usa como hash efímero del límite
        return
    path = body.path if body.path in PATHS else "other"
    host = (
        (urlparse(body.referrer).hostname or "")[:120].lower()
        if body.referrer.startswith(("http://", "https://"))
        else ""
    )
    own = (request.headers.get("host") or "").split(":")[0].lower()
    if host == own or not HOST.match(host):
        host = ""
    db.execute(
        text(
            "INSERT INTO page_visits (day, path, referrer, count) VALUES (:d, :p, :r, 1) "
            "ON CONFLICT (day, path, referrer) DO UPDATE SET count = page_visits.count + 1"
        ),
        {"d": datetime.now(UTC).date(), "p": path, "r": host},
    )
