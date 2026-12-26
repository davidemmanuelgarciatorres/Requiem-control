"""REQUIEM Spreadsheet — fase 6: IA en la hoja.

`workbook_ai_runs`: cada petición a la IA de un libro (qué se pidió, qué contestó y con qué motor) y su propuesta de
cambios. `ops` son las operaciones propuestas: solo se aplican cuando una persona con permiso de edición las autoriza, y
se borran de aquí al aplicarlas o descartarlas (lo aplicado queda en `workbook_ops`, con su inversa).

Revision ID: 0032
Revises: 0031
"""

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE workbook_ai_runs (
        id uuid PRIMARY KEY,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        workbook_id uuid NOT NULL REFERENCES workbooks(id) ON DELETE CASCADE,
        user_id uuid REFERENCES users(id) ON DELETE SET NULL,
        task varchar(16) NOT NULL,
        request text NOT NULL DEFAULT '',
        base_revision integer NOT NULL,
        status varchar(16) NOT NULL,
        result jsonb NOT NULL DEFAULT '{}'::jsonb,
        ops jsonb NOT NULL DEFAULT '{}'::jsonb,
        applied_revision integer,
        applied_by uuid REFERENCES users(id) ON DELETE SET NULL,
        applied_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ix_workbook_ai_runs_book ON workbook_ai_runs (workbook_id, created_at DESC);
    CREATE INDEX ix_workbook_ai_runs_org ON workbook_ai_runs (organization_id);
    ALTER TABLE workbook_ai_runs ENABLE ROW LEVEL SECURITY;
    CREATE POLICY workbook_ai_runs_tenant ON workbook_ai_runs FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
    """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON workbook_ai_runs TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS workbook_ai_runs")
