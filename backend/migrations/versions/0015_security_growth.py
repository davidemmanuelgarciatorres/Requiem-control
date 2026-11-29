"""Verificación en dos pasos (TOTP), prueba gratis de Premium, avisos de uso al 80 % y reportes por correo.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-29
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    -- 2FA: el secreto se guarda CIFRADO; los códigos de recuperación, solo como hash.
    ALTER TABLE users
        ADD COLUMN totp_secret_enc bytea,
        ADD COLUMN totp_pending_enc bytea,
        ADD COLUMN totp_enabled_at timestamptz,
        ADD COLUMN totp_last_step bigint,
        ADD COLUMN totp_recovery jsonb NOT NULL DEFAULT '[]'::jsonb;

    -- Segundo paso del inicio de sesión: token de un solo uso (hash), 5 minutos, intentos limitados.
    CREATE TABLE mfa_challenges (
        token_hash bytea PRIMARY KEY,
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        expires_at timestamptz NOT NULL,
        attempts integer NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT now()
    );

    -- Prueba gratis de Premium: una por organización.
    ALTER TABLE subscriptions ADD COLUMN trial_ends_at timestamptz;
    ALTER TABLE organizations ADD COLUMN trial_used_at timestamptz;

    -- Avisos de uso enviados (uno por herramienta y mes).
    CREATE TABLE usage_alerts (
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        tool varchar(32) NOT NULL,
        period_start timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (organization_id, tool, period_start)
    );
    ALTER TABLE usage_alerts ENABLE ROW LEVEL SECURITY;
    CREATE POLICY usage_alerts_tenant ON usage_alerts FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

    -- Enviar por correo el reporte de cada ejecución programada.
    ALTER TABLE automations ADD COLUMN email_report boolean NOT NULL DEFAULT false;

    -- El trabajador recorre organizaciones (sin sesión de usuario): solo obtiene identificadores.
    CREATE FUNCTION all_organization_ids() RETURNS SETOF uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT id FROM organizations ORDER BY created_at;
    $$;
    REVOKE ALL ON FUNCTION all_organization_ids() FROM PUBLIC;

    -- Panel interno de la plataforma: resumen agregado (sin datos de negocio).
    CREATE FUNCTION platform_overview()
    RETURNS TABLE (id uuid, name text, created_at timestamptz, plan text, status text, members bigint,
                   ai_spend_month numeric, trial_ends_at timestamptz)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT o.id, o.name::text, o.created_at, p.code::text, s.status::text,
               (SELECT count(*) FROM organization_members m WHERE m.organization_id = o.id),
               (SELECT COALESCE(SUM(e.cost_usd), 0) FROM ai_usage_events e
                 WHERE e.organization_id = o.id AND e.created_at >= date_trunc('month', now())),
               s.trial_ends_at
        FROM organizations o
        LEFT JOIN subscriptions s ON s.organization_id = o.id
        LEFT JOIN plans p ON p.id = s.plan_id
        ORDER BY o.created_at DESC;
    $$;
    REVOKE ALL ON FUNCTION platform_overview() FROM PUBLIC;
    """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON mfa_challenges TO {APP_ROLE};
        GRANT SELECT, INSERT, DELETE ON usage_alerts TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION all_organization_ids() TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION platform_overview() TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION IF EXISTS platform_overview();
    DROP FUNCTION IF EXISTS all_organization_ids();
    ALTER TABLE automations DROP COLUMN IF EXISTS email_report;
    DROP TABLE IF EXISTS usage_alerts, mfa_challenges;
    ALTER TABLE organizations DROP COLUMN IF EXISTS trial_used_at;
    ALTER TABLE subscriptions DROP COLUMN IF EXISTS trial_ends_at;
    ALTER TABLE users DROP COLUMN IF EXISTS totp_secret_enc, DROP COLUMN IF EXISTS totp_pending_enc,
        DROP COLUMN IF EXISTS totp_enabled_at, DROP COLUMN IF EXISTS totp_last_step, DROP COLUMN IF EXISTS totp_recovery;
    """)
