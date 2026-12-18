"""add photo critique title

Revision ID: e738662b939c
Revises: a896cfa261d3
Create Date: 2026-08-02 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e738662b939c"
down_revision: str | Sequence[str] | None = "a896cfa261d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # See core/models.py::Photo.critique_title.
    op.add_column("photos", sa.Column("critique_title", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("photos", "critique_title")
