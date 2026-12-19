"""REQUIEM Spreadsheet — fase 4: tablas dinámicas.

`workbook_sheets.pivots`: las tablas dinámicas de la hoja (la hoja donde está su resultado). Cada una guarda su rango de
origen, los campos de cada área (filtros, columnas, filas y valores), las opciones de cada campo y su diseño. Su
resultado se escribe en las celdas de la hoja, como en Excel; aquí queda además el rango que ocupa.

Revision ID: 0030
Revises: 0029
"""

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN pivots jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN IF EXISTS pivots")
