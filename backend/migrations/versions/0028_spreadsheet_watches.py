"""REQUIEM Spreadsheet — fase 4: Ventana Inspección (Fórmulas → Auditoría de fórmulas).

`workbook_sheets.watches`: las celdas que se vigilan en la hoja, `[[fila, columna], …]` en el orden en que se
agregaron (como `cellWatches` de cada hoja en XLSX). Se mueven con sus celdas al insertar o eliminar filas o columnas.

Revision ID: 0028
Revises: 0027
"""

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN watches jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN watches")
