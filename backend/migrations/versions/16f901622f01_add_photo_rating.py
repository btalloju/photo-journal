"""add photo rating

Revision ID: 16f901622f01
Revises: 88d415765aee
Create Date: 2026-07-13 15:50:17.207294

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "16f901622f01"
down_revision: str | Sequence[str] | None = "88d415765aee"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 0-10, one decimal place by convention — see core/models.py::Photo.rating.
    # Nullable; unrated photos (the vast majority pre-existing) sort/filter as
    # "no rating" rather than 0.
    op.add_column("photos", sa.Column("rating", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("photos", "rating")
