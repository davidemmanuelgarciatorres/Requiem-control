"""REQUIEM Spreadsheet — núcleo: libros, hojas, celdas dispersas y registro de operaciones (con inversas).

Revision ID: 0019
Revises: 0018
"""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE workbooks (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        name varchar(160) NOT NULL,
        settings jsonb NOT NULL DEFAULT '{}'::jsonb,
        revision integer NOT NULL DEFAULT 0,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        updated_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        deleted_at timestamptz
    );
    CREATE INDEX ix_workbooks_org ON workbooks (organization_id, updated_at DESC);

    CREATE TABLE workbook_sheets (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        workbook_id uuid NOT NULL REFERENCES workbooks(id) ON DELETE CASCADE,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        position integer NOT NULL,
        name varchar(100) NOT NULL,
        color varchar(7),
        hidden boolean NOT NULL DEFAULT false,
        row_count integer NOT NULL DEFAULT 1000 CHECK (row_count BETWEEN 1 AND 1048576),
        col_count integer NOT NULL DEFAULT 26 CHECK (col_count BETWEEN 1 AND 16384),
        frozen_rows integer NOT NULL DEFAULT 0,
        frozen_cols integer NOT NULL DEFAULT 0,
        col_widths jsonb NOT NULL DEFAULT '{}'::jsonb,
        row_heights jsonb NOT NULL DEFAULT '{}'::jsonb,
        hidden_rows jsonb NOT NULL DEFAULT '[]'::jsonb,
        hidden_cols jsonb NOT NULL DEFAULT '[]'::jsonb,
        merges jsonb NOT NULL DEFAULT '[]'::jsonb,
        deleted_at timestamptz  -- eliminada (se puede restaurar con «deshacer»)
    );
    CREATE UNIQUE INDEX uq_workbook_sheets_name ON workbook_sheets (workbook_id, lower(name)) WHERE deleted_at IS NULL;
    CREATE INDEX ix_workbook_sheets_wb ON workbook_sheets (workbook_id, position);

    -- Solo se guardan las celdas con contenido o formato (almacenamiento disperso).
    CREATE TABLE sheet_cells (
        sheet_id uuid NOT NULL REFERENCES workbook_sheets(id) ON DELETE CASCADE,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        row integer NOT NULL CHECK (row >= 0),
        col integer NOT NULL CHECK (col >= 0),
        input text,
        value jsonb,
        style jsonb,
        PRIMARY KEY (sheet_id, row, col)
    );

    -- Cada cambio es una operación con su inversa: autoguardado, deshacer, historial y auditoría.
    CREATE TABLE workbook_ops (
        id bigserial PRIMARY KEY,
        workbook_id uuid NOT NULL REFERENCES workbooks(id) ON DELETE CASCADE,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        revision integer NOT NULL,
        user_id uuid REFERENCES users(id) ON DELETE SET NULL,
        kind varchar(40) NOT NULL,
        ops jsonb NOT NULL,
        inverse jsonb NOT NULL,
        undoes bigint REFERENCES workbook_ops(id) ON DELETE SET NULL,
        undone boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (workbook_id, revision)
    );
    """)
    for table in ("workbooks", "workbook_sheets", "sheet_cells", "workbook_ops"):
        op.execute(f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY {table}_tenant ON {table} FOR ALL
            USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
        """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON workbooks, workbook_sheets, sheet_cells TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE ON workbook_ops TO {APP_ROLE};
        GRANT USAGE, SELECT ON SEQUENCE workbook_ops_id_seq TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP TABLE IF EXISTS workbook_ops;
    DROP TABLE IF EXISTS sheet_cells;
    DROP TABLE IF EXISTS workbook_sheets;
    DROP TABLE IF EXISTS workbooks;
    """)
