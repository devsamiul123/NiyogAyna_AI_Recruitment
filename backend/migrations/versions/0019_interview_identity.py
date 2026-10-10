from alembic import op
import sqlalchemy as sa

revision = "0019_interview_identity"
down_revision = "0018_interview_transcripts"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("interviews") as batch:
        batch.add_column(sa.Column("identity_result", sa.JSON()))
    op.create_table("interview_identity_references",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("candidate_id", sa.Uuid(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("encrypted_descriptor", sa.LargeBinary(), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_interview_identity_references_user_id", "interview_identity_references", ["user_id"])
    op.create_index("ix_interview_identity_references_expires_at", "interview_identity_references", ["expires_at"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM interview_identity_references")):
        raise RuntimeError("Cannot downgrade while biometric references exist")
    op.drop_table("interview_identity_references")
    with op.batch_alter_table("interviews") as batch:
        batch.drop_column("identity_result")
