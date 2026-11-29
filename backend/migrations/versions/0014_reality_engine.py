"""Business Reality Engine: modelo unificado del negocio, simulaciones versionadas, planes de decisión,
acciones autorizadas por nivel y aprendizaje (resultados reales frente a lo simulado).

Todas las tablas llevan organization_id + RLS (aislamiento estricto entre organizaciones).

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-29
"""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"
TABLES = (
    "business_profiles",
    "business_entities",
    "business_snapshots",
    "simulations",
    "simulation_versions",
    "decision_plans",
    "plan_actions",
    "plan_outcomes",
    "model_calibrations",
)


def upgrade() -> None:
    op.execute("""
    -- Hechos del negocio que los datos importados no contienen (efectivo, costos fijos, personal…),
    -- cada campo con su procedencia: los aporta una persona, no se inventan.
    CREATE TABLE business_profiles (
        organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
        data jsonb NOT NULL DEFAULT '{}'::jsonb,
        updated_by uuid REFERENCES users(id) ON DELETE SET NULL,
        updated_at timestamptz NOT NULL DEFAULT now()
    );

    -- Elementos con nombre: sucursales, proveedores, departamentos, roles…
    CREATE TABLE business_entities (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        kind varchar(32) NOT NULL CHECK (kind IN ('branch', 'supplier', 'department', 'role', 'channel', 'market')),
        name varchar(120) NOT NULL,
        attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ix_business_entities_org ON business_entities (organization_id, kind);

    -- Estado del negocio congelado en un momento (reproducibilidad de las simulaciones).
    CREATE TABLE business_snapshots (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        version integer NOT NULL,
        state jsonb NOT NULL,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (organization_id, version)
    );

    CREATE TABLE simulations (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        title varchar(160) NOT NULL,
        template varchar(48) NOT NULL,
        question text,
        latest_version integer NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ix_simulations_org ON simulations (organization_id, updated_at DESC);

    -- Cada recálculo es una versión nueva: los supuestos y resultados originales nunca se reescriben.
    CREATE TABLE simulation_versions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        simulation_id uuid NOT NULL REFERENCES simulations(id) ON DELETE CASCADE,
        version integer NOT NULL,
        snapshot_id uuid REFERENCES business_snapshots(id) ON DELETE SET NULL,
        inputs jsonb NOT NULL,
        results jsonb NOT NULL,
        engine_version varchar(16) NOT NULL,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (simulation_id, version)
    );

    CREATE TABLE decision_plans (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        simulation_id uuid REFERENCES simulations(id) ON DELETE SET NULL,
        simulation_version_id uuid REFERENCES simulation_versions(id) ON DELETE SET NULL,
        title varchar(160) NOT NULL,
        status varchar(16) NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft', 'approved', 'in_progress', 'completed', 'abandoned')),
        content jsonb NOT NULL,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        approved_by uuid REFERENCES users(id) ON DELETE SET NULL,
        approved_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ix_decision_plans_org ON decision_plans (organization_id, updated_at DESC);

    -- Acciones de un plan con su nivel de autorización; idempotentes (no se ejecutan dos veces).
    CREATE TABLE plan_actions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        plan_id uuid NOT NULL REFERENCES decision_plans(id) ON DELETE CASCADE,
        action_type varchar(48) NOT NULL,
        level smallint NOT NULL CHECK (level BETWEEN 1 AND 6),
        payload jsonb NOT NULL,
        status varchar(16) NOT NULL DEFAULT 'pending'
            CHECK (status IN ('prepared', 'pending', 'approved', 'rejected', 'executed', 'failed')),
        idempotency_key varchar(96) NOT NULL,
        requested_by uuid REFERENCES users(id) ON DELETE SET NULL,
        decided_by uuid REFERENCES users(id) ON DELETE SET NULL,
        decided_at timestamptz,
        result jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (organization_id, idempotency_key)
    );

    -- Resultados reales de un plan aprobado, por mes desde su inicio.
    CREATE TABLE plan_outcomes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        plan_id uuid NOT NULL REFERENCES decision_plans(id) ON DELETE CASCADE,
        month integer NOT NULL CHECK (month BETWEEN 1 AND 60),
        actual jsonb NOT NULL,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (plan_id, month)
    );

    -- Evidencia de qué tan acertados fueron los supuestos (real ÷ estimado). Se SUGIERE, no se aplica sola.
    CREATE TABLE model_calibrations (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        template varchar(48) NOT NULL,
        assumption varchar(48) NOT NULL,
        ratio numeric(10, 4) NOT NULL CHECK (ratio > 0),
        plan_id uuid REFERENCES decision_plans(id) ON DELETE CASCADE,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (plan_id, assumption)
    );
    """)
    for t in TABLES:
        op.execute(f"""
        ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY {t}_tenant ON {t} FOR ALL
            USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
        """)
    grants = "\n".join(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {APP_ROLE};" for t in TABLES)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        {grants}
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS " + ", ".join(reversed(TABLES)) + " CASCADE")
