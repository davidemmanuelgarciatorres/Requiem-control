"""Configuración por variables de entorno (ver .env.example en la raíz)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"

    # La API se conecta con un rol SIN privilegios de propietario ni BYPASSRLS,
    # de modo que la Row-Level Security de PostgreSQL siempre aplica.
    database_url: str = "postgresql+psycopg://requiem_app:requiem_app_dev@localhost:5432/requiem_control"
    # Las migraciones usan el rol propietario de las tablas.
    migration_database_url: str = "postgresql+psycopg://requiem_owner:requiem_owner_dev@localhost:5432/requiem_control"

    session_cookie_name: str = "rc_session"
    csrf_header_name: str = "X-CSRF-Token"
    allowed_origins: list[str] = ["http://localhost:5173", "http://localhost:4173"]
    max_json_body_bytes: int = 1_000_000
    session_ttl_hours: int = Field(default=24 * 7, ge=1, le=24 * 30)
    # En producción las cookies deben ser Secure (solo HTTPS).
    cookie_secure: bool = False
    # Solo detrás de un proxy de confianza que fija X-Forwarded-Host (GitHub Codespaces). Nunca en producción directa.
    trust_forwarded_host: bool = False
    trusted_proxy_suffix: str = ".app.github.dev"

    login_rate_limit: int = Field(default=5, ge=1)
    login_rate_window_seconds: int = Field(default=60, ge=1)
    # Tope por cuenta sin importar la IP (frena a quien prueba contraseñas desde muchas IPs); se reinicia al entrar.
    login_account_rate_limit: int = Field(default=20, ge=1)
    login_account_rate_window_seconds: int = Field(default=900, ge=1)
    # Códigos del segundo paso por persona, sumando todos sus intentos (no solo los de un desafío).
    mfa_rate_limit: int = Field(default=10, ge=1)
    mfa_rate_window_seconds: int = Field(default=900, ge=1)

    password_min_length: int = Field(default=10, ge=8)

    # Ingesta de datos (Fase 3)
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    max_uncompressed_bytes: int = Field(default=100 * 1024 * 1024, ge=1024)  # XLSX descomprimido (anti zip-bomb)
    max_import_rows: int = Field(default=100_000, ge=1)
    max_import_columns: int = Field(default=200, ge=1)

    # Proveedor de IA (Fase 4). "mock" por defecto: no consume créditos. Para usar Claude:
    # AI_PROVIDER=anthropic y una credencial del SDK (ANTHROPIC_API_KEY o `ant auth login`).
    ai_provider: Literal["mock", "anthropic", "gemini"] = "mock"
    # Claude es un proveedor adicional (opcional). Nunca Opus por omisión: Sonnet es el modelo avanzado.
    anthropic_model: str = "claude-sonnet-5-5"
    # Modelo del nivel «IA básica» (plan gratuito): más ligero y económico.
    anthropic_model_basic: str = "claude-haiku-5-5"
    anthropic_effort: Literal["low", "medium", "high"] = "medium"
    ai_timeout_seconds: float = Field(default=90.0, gt=0)
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    # Precios por millón de tokens (USD) para estimar el costo. Si se dejan vacíos se usan los precios
    # publicados del modelo elegido (tabla en app/agents/providers.py).
    anthropic_input_usd_per_mtok: float | None = None
    anthropic_output_usd_per_mtok: float | None = None
    # Gemini (Google AI Studio). La clave va SOLO en el servidor: GEMINI_API_KEY (nunca en Git ni en el frontend).
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_model_basic: str = "gemini-2.5-flash-lite"
    gemini_api_base: str = "https://generativelanguage.googleapis.com/v1beta"
    # Capa gratuita: costo 0. Si se usa la capa de pago, configura los precios del modelo elegido.
    # Precios para la contabilidad interna. Vacío = precio de lista del catálogo (aunque uses la capa
    # gratuita: así los presupuestos nunca suponen cuotas ilimitadas).
    gemini_input_usd_per_mtok: float | None = None
    gemini_output_usd_per_mtok: float | None = None

    # Enrutamiento y control de costos de IA.
    ai_cache_ttl_seconds: int = Field(default=600, ge=0)
    ai_org_calls_per_minute: int = Field(default=20, ge=1)
    ai_cooldown_seconds: int = Field(default=120, ge=10)
    # Tope de gasto de IA de TODO el servidor por mes (USD). 0 = sin llamadas de pago.
    ai_global_monthly_budget_usd: float = Field(default=25.0, ge=0)

    # Ejecución de agentes: "inline" (tarea en segundo plano del propio servidor web; desarrollo y pruebas)
    # o "worker" (la API solo encola; `python -m app.worker` las procesa en otro proceso; producción).
    execution_mode: Literal["inline", "worker"] = "inline"
    worker_poll_seconds: float = Field(default=2.0, gt=0)
    worker_stale_minutes: int = Field(default=15, ge=1)

    # --- Fase 6 — Integraciones (solo servidor) ---------------------------------------------
    # Clave Fernet (urlsafe base64 de 32 bytes) para cifrar tokens OAuth en la base de datos.
    # Generar: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    integrations_encryption_key: SecretStr | None = None
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    # Debe coincidir EXACTAMENTE con la URI registrada en Google Cloud (mismo dominio que la app).
    google_oauth_redirect_uri: str = "http://localhost:5173/api/integrations/google/callback"
    # Solo para desarrollo/pruebas: permite integraciones en el plan gratuito (en producción: false).
    allow_integrations_on_free: bool = False

    # --- Fase 8 — Cobros (Stripe). Sin estas variables no se cobra nada y la app lo indica. -----------
    # Usa primero las claves de PRUEBA (sk_test_…, whsec_…): no mueven dinero real.
    billing_provider: Literal["none", "stripe"] = "none"
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_price_premium: str | None = None  # ID del precio mensual de Premium (MXN $400) en Stripe
    public_app_url: str = "http://localhost:5173"  # dirección pública de la app (para volver tras pagar)

    # --- Correo (recuperar contraseña, verificar correo, invitaciones) --------------------------
    # console: solo desarrollo (el enlace se escribe en el registro del servidor); en producción se ignora.
    # smtp: cualquier proveedor (Resend, Brevo, SES, Gmail Workspace…) con usuario y contraseña SMTP.
    email_provider: Literal["console", "smtp", "none"] = "console"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = True
    email_from: str = "REQUIEM CONTROL <no-reply@localhost>"

    # Tipo de cambio de referencia (pesos por dólar) para mostrar el precio aproximado en USD.
    # Actualízalo periódicamente; vacío o 0 = no mostrar dólares.
    usd_mxn_rate: float | None = 18.0

    # Pago por transferencia (SPEI): datos de TU cuenta que verán los clientes al pagar. Vacío = no se ofrece.
    payment_transfer_bank: str | None = None
    payment_transfer_holder: str | None = None
    payment_transfer_clabe: str | None = None

    # Facturación CFDI con Facturapi. Vacío = apagada (no se ofrece ni se llama al proveedor).
    # sk_test_… ensaya sin timbrar ante el SAT; sk_live_… emite facturas reales (requiere tu CSD en Facturapi).
    facturapi_key: SecretStr | None = None
    # Clave de producto/servicio del SAT para la suscripción (confírmala con tu contador).
    invoice_product_key: str = "81112106"

    # Mensajes del formulario de contacto por IP y hora (protección contra spam).
    contact_rate_limit: int = Field(default=5, ge=1)

    # Correos con acceso al panel interno de la plataforma (separados por coma). Vacío = nadie.
    platform_admin_emails: str = ""

    # Datos del responsable que aparecen en el aviso de privacidad y los términos (públicos).
    legal_entity_name: str | None = None
    legal_address: str | None = None
    legal_contact_email: str | None = None
    legal_updated_on: str | None = None  # AAAA-MM-DD de la última revisión de los textos


def production_problems(s: "Settings") -> list[str]:
    """Configuraciones inseguras que impiden arrancar en producción (la app falla rápido y lo dice)."""
    problems = []
    if not s.cookie_secure:
        problems.append("COOKIE_SECURE debe ser true (HTTPS)")
    if "_dev@" in s.database_url or "_dev@" in s.migration_database_url:
        problems.append("DATABASE_URL usa las contraseñas de desarrollo")
    if any(o.startswith("http://") for o in s.allowed_origins):
        problems.append("ALLOWED_ORIGINS debe usar solo https://")
    if s.allow_integrations_on_free:
        problems.append("ALLOW_INTEGRATIONS_ON_FREE debe ser false")
    if s.trust_forwarded_host:
        problems.append("TRUST_FORWARDED_HOST solo es para GitHub Codespaces")
    if not s.public_app_url.startswith("https://"):
        problems.append("PUBLIC_APP_URL debe usar https://")
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
