"""Add revocable interview-only invitation access."""
from alembic import op
import sqlalchemy as sa

revision = "0034_interview_guest_access"
down_revision = "0033_invitation_body_template"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("interview_access_grants",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("invitation_id", sa.Uuid(), sa.ForeignKey("interview_invitations.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("interview_id", sa.Uuid(), sa.ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_interview_access_grants_interview_id", "interview_access_grants", ["interview_id"])
    op.create_table("interview_guest_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("grant_hash", sa.String(64), sa.ForeignKey("interview_access_grants.token_hash", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_interview_guest_sessions_grant_hash", "interview_guest_sessions", ["grant_hash"])


def downgrade():
    op.drop_table("interview_guest_sessions")
    op.drop_table("interview_access_grants")
