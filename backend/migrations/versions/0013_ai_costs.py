"""Control de costos de IA: registro de consumo, caché de respuestas, pausa por proveedor, gasto global,
modelos por plan (enrutamiento) y nuevos límites de los planes.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-29
"""

import json

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"

# Límites y modelos por plan. Todo vive en la tabla `plans`: se cambia con UPDATE, sin tocar código.
FREE = {
    "reports": "basic",
    "integrations": False,
    "history_days": 30,
    "ai_tier": "basic",
    "ai_model_simple": "gemini-2.5-flash-lite",
    "ai_model_complex": "gemini-2.5-flash-lite",
    "ai_monthly_budget_usd": 0.5,
    "max_assistant_questions": 50,
    "max_imports": 10,
    "max_exports": 15,
    "max_automations": 2,
}
PREMIUM = {
    "reports": "advanced",
    "integrations": True,
    "history_days": 365,
    "ai_tier": "advanced",
    "ai_model_simple": "gemini-2.5-flash-lite",
    "ai_model_complex": "gemini-2.5-flash",
    "ai_monthly_budget_usd": 8.0,
    "max_assistant_questions": 1000,
    "max_imports": 200,
    "max_exports": 300,
    "max_automations": 15,
}


def _j(d: dict[str, object]) -> str:
    return json.dumps(d).replace("'", "''")


def upgrade() -> None:
    op.execute("""
    -- Cada llamada (o intento) a un proveedor de IA: tokens, costo estimado y resultado.
    CREATE TABLE ai_usage_events (
        id bigserial PRIMARY KEY,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        user_id uuid REFERENCES users(id) ON DELETE SET NULL,
        feature varchar(32) NOT NULL,
        agent_id varchar(64),
        provider varchar(32) NOT NULL,
        model varchar(64) NOT NULL,
        complexity varchar(16) NOT NULL,
        status varchar(24) NOT NULL,
        error_code varchar(48),
        input_tokens integer NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
        output_tokens integer NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
        cost_usd numeric(12, 6) NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
        created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ix_ai_usage_org_time ON ai_usage_events (organization_id, created_at);
    CREATE INDEX ix_ai_usage_time ON ai_usage_events (created_at);
    ALTER TABLE ai_usage_events ENABLE ROW LEVEL SECURITY;
    CREATE POLICY ai_usage_tenant ON ai_usage_events FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

    -- Respuestas recientes para no pagar dos veces la misma solicitud (por organización).
    CREATE TABLE ai_response_cache (
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        key_hash bytea NOT NULL,
        model varchar(64) NOT NULL,
        result jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (organization_id, key_hash)
    );
    ALTER TABLE ai_response_cache ENABLE ROW LEVEL SECURITY;
    CREATE POLICY ai_cache_tenant ON ai_response_cache FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

    -- Pausa de un proveedor tras agotar su cuota (429): sin datos de clientes, global.
    CREATE TABLE ai_provider_cooldowns (
        provider varchar(32) PRIMARY KEY,
        until timestamptz NOT NULL,
        reason varchar(48) NOT NULL
    );

    -- Gasto total de IA desde una fecha (todas las organizaciones): solo devuelve una cifra agregada.
    CREATE FUNCTION ai_global_spend_since(p_since timestamptz)
    RETURNS numeric LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT COALESCE(SUM(cost_usd), 0) FROM ai_usage_events WHERE created_at >= p_since;
    $$;
    REVOKE ALL ON FUNCTION ai_global_spend_since(timestamptz) FROM PUBLIC;

    -- Nuevos límites mensuales (columnas del plan).
    UPDATE plans SET max_monthly_executions = 50, max_members = 3 WHERE code = 'free';
    UPDATE plans SET max_monthly_executions = 1000, max_members = 15 WHERE code = 'premium';
    """)
    op.execute(f"UPDATE plans SET features = '{_j(FREE)}'::jsonb WHERE code = 'free'")
    op.execute(f"UPDATE plans SET features = '{_j(PREMIUM)}'::jsonb WHERE code = 'premium'")
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT ON ai_usage_events TO {APP_ROLE};
        GRANT USAGE, SELECT ON SEQUENCE ai_usage_events_id_seq TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE, DELETE ON ai_response_cache TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE, DELETE ON ai_provider_cooldowns TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION ai_global_spend_since(timestamptz) TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION IF EXISTS ai_global_spend_since(timestamptz);
    DROP TABLE IF EXISTS ai_provider_cooldowns, ai_response_cache, ai_usage_events;
    UPDATE plans SET max_monthly_executions = 100 WHERE code = 'free';
    UPDATE plans SET max_monthly_executions = 2000 WHERE code = 'premium';
    UPDATE plans SET features = features - 'ai_model_simple' - 'ai_model_complex' - 'ai_monthly_budget_usd';
    """)
