"""Personal shelves for external catalogs."""

import sqlalchemy as sa
from alembic import op

revision = "961d3287a46f"
down_revision = "862ccac105d3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "media_entries",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("external_id", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("subtitle", sa.String(320), nullable=False),
        sa.Column("poster", sa.String(1024), nullable=False),
        sa.Column("score", sa.Integer()),
        sa.Column("saved", sa.Boolean(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.CheckConstraint("score BETWEEN 1 AND 5"),
    )
    op.create_index("ix_media_owner_time", "media_entries", ["user_id", "updated"])


def downgrade():
    op.drop_table("media_entries")
