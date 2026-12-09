"""Cifrado de información sensible en reposo (Fernet: AES-128-CBC + HMAC-SHA256).

Las descripciones, ubicaciones aproximadas, notas internas y archivos de evidencia se guardan
cifrados. Sin la clave (MV_ENCRYPTION_KEY) la base de datos y la carpeta de evidencias no se pueden leer.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets

from cryptography.fernet import Fernet, InvalidToken

from .config import Settings

log = logging.getLogger("mexico_vigila.crypto")


class ConfigurationError(RuntimeError):
    pass


class Cipher:
    def __init__(self, key: str) -> None:
        try:
            self._fernet = Fernet(key.encode() if isinstance(key, str) else key)
        except (ValueError, TypeError) as exc:  # clave mal formada
            raise ConfigurationError("MV_ENCRYPTION_KEY no es una clave Fernet válida") from exc
        # Clave derivada para huellas (HMAC) de códigos de seguimiento.
        self._mac_key = hashlib.sha256(b"mv-followup|" + key.encode()).digest()

    def encrypt_text(self, value: str | None) -> bytes | None:
        if value is None or value == "":
            return None
        return self._fernet.encrypt(value.encode("utf-8"))

    def decrypt_text(self, token: bytes | None) -> str | None:
        if token is None:
            return None
        try:
            return self._fernet.decrypt(token).decode("utf-8")
        except InvalidToken:
            log.error("No se pudo descifrar un campo: ¿cambió la clave?")
            return None

    def encrypt_bytes(self, data: bytes) -> bytes:
        return self._fernet.encrypt(data)

    def decrypt_bytes(self, token: bytes) -> bytes:
        return self._fernet.decrypt(token)

    def fingerprint(self, code: str) -> str:
        """Huella no reversible de un código de seguimiento (no se guarda el código)."""
        return hmac.new(self._mac_key, code.strip().upper().encode(), hashlib.sha256).hexdigest()


def resolve_key(settings: Settings) -> str:
    if settings.encryption_key:
        return settings.encryption_key
    if settings.is_production:
        raise ConfigurationError(
            "MV_ENCRYPTION_KEY es obligatoria en producción. Genere una con: "
            'python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"'
        )
    # Desarrollo: clave local fuera del control de versiones (var/ está en .gitignore).
    key_file = settings.db_path.parent / "dev-encryption.key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if not key_file.exists():
        key_file.write_text(Fernet.generate_key().decode())
        key_file.chmod(0o600)
        log.warning("Se generó una clave de cifrado SOLO para desarrollo en %s", key_file)
    return key_file.read_text().strip()


def random_code(groups: int = 4, size: int = 4) -> str:
    """Código legible sin caracteres ambiguos, p. ej. 7KQ2-M9XD-... (≈80 bits con 4×4)."""
    alphabet = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(size)) for _ in range(groups))
