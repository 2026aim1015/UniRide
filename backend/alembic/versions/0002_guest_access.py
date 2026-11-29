"""guest access: temporary guest accounts and invitation codes

Revision ID: 0002_guest_access
Revises: 0001_initial
Create Date: 2026-11-29
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_guest_access"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing users keep working: they become "institutional" with no expiry.
    op.add_column("profiles", sa.Column("email", sa.Text(), nullable=True))
    op.add_column("profiles", sa.Column("user_type", sa.Text(), server_default="institutional", nullable=False))
    op.add_column("profiles", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("profiles", sa.Column("invited_by", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_profiles_invited_by", "profiles", "profiles", ["invited_by"], ["id"], ondelete="SET NULL")
    op.create_check_constraint("ck_profiles_user_type", "profiles", "user_type IN ('institutional', 'guest')")
    op.create_check_constraint("ck_profiles_guest_has_expiry", "profiles", "user_type <> 'guest' OR expires_at IS NOT NULL")

    op.create_table(
        "guest_invitations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("code_hash", sa.Text(), nullable=False),
        sa.Column("code_hint", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("max_uses", sa.Integer(), server_default="1", nullable=False),
        sa.Column("used_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("duration_days > 0", name="ck_guest_invitations_duration"),
        sa.CheckConstraint("max_uses > 0", name="ck_guest_invitations_max_uses"),
        sa.CheckConstraint("used_count >= 0 AND used_count <= max_uses", name="ck_guest_invitations_used_count"),
        sa.ForeignKeyConstraint(["created_by"], ["profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
    )
    # Same protection as every other table: the public Supabase key must not read invitation hashes.
    op.execute("ALTER TABLE guest_invitations ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("guest_invitations")
    op.drop_constraint("ck_profiles_guest_has_expiry", "profiles", type_="check")
    op.drop_constraint("ck_profiles_user_type", "profiles", type_="check")
    op.drop_constraint("fk_profiles_invited_by", "profiles", type_="foreignkey")
    op.drop_column("profiles", "invited_by")
    op.drop_column("profiles", "expires_at")
    op.drop_column("profiles", "user_type")
    op.drop_column("profiles", "email")
