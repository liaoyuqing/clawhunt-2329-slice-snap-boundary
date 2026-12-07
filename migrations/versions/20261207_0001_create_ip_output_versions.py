"""create ip_output_versions

Revision ID: 20261207_0001
Revises:
Create Date: 2026-12-07 00:00:00+00:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261207_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ip_output_versions",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"), nullable=False,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "output_type", sa.String(length=32),
            server_default=sa.text("'clip_script'"), nullable=False,
        ),
        sa.Column("source_task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_ip_output_versions"),
        sa.UniqueConstraint(
            "org_id", "site_id", "output_type", "source_task_id", "version_no",
            name="uq_ip_output_versions_scope_version",
        ),
    )
    op.create_index(
        "ix_ip_output_versions_lookup",
        "ip_output_versions",
        ["org_id", "site_id", "output_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ip_output_versions_lookup", table_name="ip_output_versions")
    op.drop_table("ip_output_versions")
