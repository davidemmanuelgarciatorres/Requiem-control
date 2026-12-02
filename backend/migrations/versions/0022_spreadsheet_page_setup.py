"""REQUIEM Spreadsheet — fase 3: configuración de página de cada hoja.

`workbook_sheets.page_setup`: orientación, tamaño de papel, márgenes, escala o ajuste a páginas, área de impresión,
filas y columnas que se repiten, encabezado y pie, saltos de página, líneas de cuadrícula y centrado (como Excel).
Un objeto vacío significa la configuración predeterminada.

Revision ID: 0022
Revises: 0021
"""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN page_setup jsonb NOT NULL DEFAULT '{}'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN page_setup")
