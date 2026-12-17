"""REQUIEM Spreadsheet — fase 4: el esquema de cada hoja (Datos → Agrupar, Desagrupar, Subtotal).

`workbook_sheets.outline`: los niveles de esquema de las filas y de las columnas como tramos `[inicio, fin, nivel]`
(1 a 7, como Excel), los grupos contraídos (su primer índice y su nivel) y dónde van los resúmenes (`below`,
`right`). Un diccionario vacío significa que la hoja no tiene esquema.

Revision ID: 0027
Revises: 0026
"""

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN outline jsonb NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN outline")
