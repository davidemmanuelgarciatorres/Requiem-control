"""REQUIEM Spreadsheet — fase 4: vistas personalizadas.

`workbooks.views`: las vistas personalizadas del libro (Vista → Vistas personalizadas). Cada una guarda, con su nombre,
la hoja activa, el zoom, lo que se muestra y, de cada hoja, la selección, lo inmovilizado y, si se pidió, las filas y
columnas ocultas con el filtro y la configuración de impresión.

Revision ID: 0031
Revises: 0030
"""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE workbooks ADD COLUMN views jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE workbooks DROP COLUMN IF EXISTS views")
