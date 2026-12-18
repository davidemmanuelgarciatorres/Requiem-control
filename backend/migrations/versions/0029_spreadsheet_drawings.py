"""REQUIEM Spreadsheet — fase 4: objetos de dibujo (imágenes, formas, cuadros de texto, íconos…).

`workbook_sheets.objects`: los objetos que flotan sobre la hoja, en orden de abajo hacia arriba (el último se ve
encima). Cada uno se ancla a una celda (fila, columna y desplazamiento en píxeles) y se mueve con ella al insertar o
eliminar filas y columnas, como «Mover pero no cambiar tamaño con celdas» de Excel.

`workbook_images`: las imágenes que suben las personas (o que trae un archivo importado), ya revisadas y vueltas a
codificar sin metadatos. Son del libro (las usan sus objetos y sus celdas) y se copian al duplicarlo.

Revision ID: 0029
Revises: 0028
"""

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE workbook_sheets ADD COLUMN objects jsonb NOT NULL DEFAULT '[]'::jsonb;
    CREATE TABLE workbook_images (
        workbook_id uuid NOT NULL REFERENCES workbooks(id) ON DELETE CASCADE,
        id uuid NOT NULL,
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        mime varchar(20) NOT NULL,
        width integer NOT NULL,
        height integer NOT NULL,
        size integer NOT NULL,
        sha256 char(64) NOT NULL,
        data bytea NOT NULL,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (workbook_id, id)
    );
    CREATE INDEX ix_workbook_images_hash ON workbook_images (workbook_id, sha256);
    ALTER TABLE workbook_images ENABLE ROW LEVEL SECURITY;
    CREATE POLICY workbook_images_tenant ON workbook_images FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
    """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON workbook_images TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP TABLE IF EXISTS workbook_images;
    ALTER TABLE workbook_sheets DROP COLUMN IF EXISTS objects;
    """)
