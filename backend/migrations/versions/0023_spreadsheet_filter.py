"""REQUIEM Spreadsheet — fase 4: filtro automático de cada hoja (Datos → Filtrar).

`workbook_sheets.auto_filter`: el rango del filtro (su primera fila son los títulos), el criterio de cada columna
filtrada y las filas que el filtro oculta (aparte de las que se ocultan a mano). Un objeto vacío significa que la hoja
no tiene filtro.

Revision ID: 0023
Revises: 0022
"""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN auto_filter jsonb NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN auto_filter")
