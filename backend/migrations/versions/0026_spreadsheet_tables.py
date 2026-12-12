"""REQUIEM Spreadsheet — fase 4: tablas de cada hoja (Insertar → Tabla, Inicio → Dar formato como tabla).

`workbook_sheets.tables`: las tablas de la hoja, cada una con su nombre (único en el libro), su rango (encabezados,
datos y totales), sus columnas (el nombre de cada una y lo que muestra en la fila de totales), su estilo y sus opciones
(filas con bandas, primera y última columna, botón de filtro…). Una lista vacía significa que la hoja no tiene tablas.

Revision ID: 0026
Revises: 0025
"""

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets ADD COLUMN tables jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbook_sheets DROP COLUMN tables")
