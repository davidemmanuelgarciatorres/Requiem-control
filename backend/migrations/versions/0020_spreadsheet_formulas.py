"""REQUIEM Spreadsheet — fase 2: índice de dependencias de fórmulas para recalcular solo lo afectado.

Revision ID: 0020
Revises: 0019
"""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE workbooks ADD COLUMN calc_version integer NOT NULL DEFAULT 0;

    CREATE TABLE sheet_formulas (
        sheet_id uuid NOT NULL REFERENCES workbook_sheets(id) ON DELETE CASCADE,
        row integer NOT NULL,
        col integer NOT NULL,
        workbook_id uuid NOT NULL REFERENCES workbooks(id) ON DELETE CASCADE,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        volatile boolean NOT NULL DEFAULT false,
        PRIMARY KEY (sheet_id, row, col)
    );
    CREATE INDEX ix_sheet_formulas_volatile ON sheet_formulas (workbook_id) WHERE volatile;

    CREATE TABLE sheet_formula_refs (
        id bigserial PRIMARY KEY,
        sheet_id uuid NOT NULL,
        row integer NOT NULL,
        col integer NOT NULL,
        workbook_id uuid NOT NULL REFERENCES workbooks(id) ON DELETE CASCADE,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        ref_sheet_id uuid NOT NULL REFERENCES workbook_sheets(id) ON DELETE CASCADE,
        r0 integer NOT NULL,
        c0 integer NOT NULL,
        r1 integer NOT NULL,
        c1 integer NOT NULL,
        FOREIGN KEY (sheet_id, row, col) REFERENCES sheet_formulas (sheet_id, row, col) ON DELETE CASCADE
    );
    CREATE INDEX ix_formula_refs_target ON sheet_formula_refs (ref_sheet_id, c0, r0);
    CREATE INDEX ix_formula_refs_cell ON sheet_formula_refs (sheet_id, row, col);
    """)
    for table in ("sheet_formulas", "sheet_formula_refs"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY {table}_tenant ON {table} FOR ALL
            USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
        """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON sheet_formulas, sheet_formula_refs TO {APP_ROLE};
        GRANT USAGE, SELECT ON SEQUENCE sheet_formula_refs_id_seq TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP TABLE IF EXISTS sheet_formula_refs;
    DROP TABLE IF EXISTS sheet_formulas;
    ALTER TABLE workbooks DROP COLUMN IF EXISTS calc_version;
    """)
