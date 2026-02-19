"""add review_result column and REVIEWING status

Revision ID: 20260218121859
Revises:
Create Date: 2026-02-18 12:18:59

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "20260218121859"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add REVIEWING value to the DSStatus enum
    # PostgreSQL requires ADD VALUE for existing enum types
    op.execute("ALTER TYPE dsstatus ADD VALUE IF NOT EXISTS 'reviewing' AFTER 'translating'")

    # Add review_result JSON column to discharge_summaries
    op.add_column(
        "discharge_summaries",
        sa.Column("review_result", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("discharge_summaries", "review_result")
    # Note: PostgreSQL does not support removing enum values without recreating the type.
    # To fully revert the enum change, recreate the type manually if needed.
