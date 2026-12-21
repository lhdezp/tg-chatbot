"""document content and broadcast scheduling

Revision ID: 0002_content_scheduling
Revises: 0001_initial
Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_content_scheduling"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("content", sa.LargeBinary(), nullable=True),
    )
    op.add_column(
        "broadcasts",
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "broadcasts",
        sa.Column("admin_chat_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "broadcasts",
        sa.Column("status_message_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "broadcasts",
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "broadcasts",
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_broadcasts_status_scheduled",
        "broadcasts",
        ["status", "scheduled_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_broadcasts_status_scheduled", table_name="broadcasts")
    for column in (
        "error",
        "cancel_requested",
        "status_message_id",
        "admin_chat_id",
        "scheduled_at",
    ):
        op.drop_column("broadcasts", column)
    op.drop_column("documents", "content")
