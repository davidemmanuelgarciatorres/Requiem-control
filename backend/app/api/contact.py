"""Formulario de contacto y soporte (público). Envía el mensaje por correo a quien opera la plataforma."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app import audit, mailer
from app.api.deps import client_ip
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError
from app.security.rate_limit import RateLimiter

router = APIRouter(prefix="/api/contact", tags=["contact"])
contact_limiter = RateLimiter(get_settings().contact_rate_limit, 3600)


class ContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr = Field(max_length=254)
    topic: str = Field(default="support", pattern=r"^(sales|support|other)$")
    message: str = Field(min_length=5, max_length=3000)
    website: str = Field(default="", max_length=200)  # trampa para bots: las personas no la ven


def _recipients() -> list[str]:
    s = get_settings()
    out = [e.strip() for e in s.platform_admin_emails.split(",") if e.strip()]
    if s.legal_contact_email:
        out.append(s.legal_contact_email)
    return sorted(set(out))


def available() -> bool:
    """Si el formulario puede entregar mensajes (hay a quién y con qué enviarlos)."""
    return bool(_recipients()) and mailer.configured()


@router.post("", status_code=202)
def contact(body: ContactIn, request: Request, db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    ip = client_ip(request) or "?"
    if body.website:  # un bot llenó el campo oculto: se responde igual, sin enviar nada
        return {"ok": True}
    if not contact_limiter.hit(f"contact:{ip}"):
        raise ApiError(429, "auth.rate_limited", "Demasiados mensajes. Intenta más tarde.")
    to = _recipients()
    if not available():
        raise ApiError(503, "contact.not_configured", "El formulario de contacto no está disponible por ahora.")
    name = body.name.replace("\r", " ").replace("\n", " ")  # sin saltos de línea en el asunto
    subject = f"[REQUIEM · {body.topic}] {name[:80]}"
    text = f"De: {body.name} <{body.email}>\nTema: {body.topic}\n\n{body.message}\n"
    for addr in to:
        mailer.send(addr, subject, text)
    audit.record(db, "contact.message", details={"topic": body.topic, "email_domain": str(body.email).split("@")[-1]})
    return {"ok": True}
