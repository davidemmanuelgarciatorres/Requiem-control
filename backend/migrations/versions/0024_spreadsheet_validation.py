"""REQUIEM Spreadsheet — fase 4: validación de datos de cada hoja (Datos → Validación de datos).

`workbook_sheets.validations`: las reglas de la hoja (tipo, criterio, valores o fórmulas, mensaje de entrada y mensaje
de error), cada una con los rangos donde vale. Una lista vacía significa que la hoja no tiene validación.

Revision ID: 0024
Revises: 0023
"""

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN validations jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN validations")
