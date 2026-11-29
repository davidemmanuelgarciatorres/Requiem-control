"""Tareas de operación que se hacen desde el servidor (requieren acceso a la máquina, no a la página).

Uso (en el servidor, dentro de la carpeta del proyecto):

    docker compose -f docker-compose.prod.yml exec api python -m app.admin_cli verify-email tu@correo.com

verify-email  Marca como verificado el correo de una cuenta. Sirve para que quien opera la plataforma entre al
              panel interno aunque todavía no haya configurado el envío de correos. Solo verifica una cuenta que
              TÚ creaste y con la que puedes iniciar sesión: si el correo aparece como «ya usado» al registrarte,
              otra persona lo registró antes; en ese caso no lo verifiques.
"""

import sys
from datetime import UTC, datetime

from sqlalchemy import func, select

from app import audit
from app.db import _session_factory
from app.models import User


def verify_email(email: str, assume_yes: bool = False) -> int:
    db = _session_factory()()
    try:
        user = db.execute(select(User).where(func.lower(User.email) == email.strip().lower())).scalar_one_or_none()
        if user is None:
            print(f"No existe una cuenta con el correo {email}. Primero regístrate en la página.")
            return 1
        if user.email_verified_at is not None:
            print(f"El correo {user.email} ya estaba verificado.")
            return 0
        print(f"Cuenta: {user.email} · nombre: {user.full_name} · creada: {user.created_at:%Y-%m-%d %H:%M} UTC")
        if not assume_yes:
            try:
                answer = input("¿Es tu cuenta y puedes iniciar sesión con ella? Escribe «si» para verificarla: ")
            except EOFError:
                answer = ""
            if answer.strip().lower() not in ("si", "sí"):
                print("No se hizo ningún cambio.")
                return 1
        user.email_verified_at = datetime.now(UTC)
        audit.record(db, "auth.email_verified_by_operator", user_id=user.id, target_type="user", target_id=user.id)
        db.commit()
        print(f"Listo: el correo {user.email} quedó verificado.")
        return 0
    finally:
        db.close()


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--yes"]
    if len(args) == 2 and args[0] == "verify-email":
        return verify_email(args[1], assume_yes="--yes" in argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
