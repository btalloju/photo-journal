"""add photo critique

Revision ID: a896cfa261d3
Revises: 16f901622f01
Create Date: 2026-08-02 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a896cfa261d3"
down_revision: str | Sequence[str] | None = "16f901622f01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Freeform text, nullable — see core/models.py::Photo.critique_markdown.
    op.add_column("photos", sa.Column("critique_markdown", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("photos", "critique_markdown")
