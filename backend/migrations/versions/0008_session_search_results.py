"""session-scoped search snapshots

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "search_results",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("media_type", sa.String(length=5), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("imdb", sa.String(length=16), nullable=True),
        sa.Column("tvmaze_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("year", sa.String(length=32), nullable=True),
        sa.Column("image", sa.String(length=512), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "media_type IN ('tv', 'movie')", name=op.f("ck_search_results_media_type")
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["sessions.session_id"],
            name=op.f("fk_search_results_session_id_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_results")),
    )
    op.create_index(
        "ix_search_results_lookup",
        "search_results",
        ["session_id", "media_type", "imdb"],
    )


def downgrade() -> None:
    op.drop_index("ix_search_results_lookup", table_name="search_results")
    op.drop_table("search_results")
