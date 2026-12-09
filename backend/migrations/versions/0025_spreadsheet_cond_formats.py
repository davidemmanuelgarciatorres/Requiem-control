"""REQUIEM Spreadsheet — fase 4: formato condicional de cada hoja (Inicio → Formato condicional).

`workbook_sheets.cond_formats`: las reglas de la hoja en orden de prioridad (la primera se evalúa primero), cada una
con su tipo (valor de la celda, texto, fechas, duplicados, superiores e inferiores, promedio, fórmula, escala de
color, barra de datos o conjunto de iconos), su criterio, el formato que aplica y los rangos donde vale. Una lista
vacía significa que la hoja no tiene formato condicional.

Revision ID: 0025
Revises: 0024
"""

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN cond_formats jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN cond_formats")
