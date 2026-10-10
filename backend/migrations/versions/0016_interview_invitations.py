from alembic import op
import sqlalchemy as sa

revision = "0016_interview_invitations"
down_revision = "0015_semantic_screening"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "interview_invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cv_id", sa.Uuid(), sa.ForeignKey("application_cvs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score_id", sa.Uuid(), sa.ForeignKey("cv_scoring_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_version", sa.Integer(), nullable=False),
        sa.Column("cv_revision", sa.Integer(), nullable=False),
        sa.Column("recipient", sa.String(320), nullable=False),
        sa.Column("candidate_name", sa.String(200), nullable=False),
        sa.Column("job_title", sa.String(200), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("meeting_url", sa.String(2000), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(300)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("cv_id", "job_version"),
    )
    for field in ["job_id", "cv_id", "status"]:
        op.create_index(f"ix_interview_invitations_{field}", "interview_invitations", [field])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM interview_invitations")):
        raise RuntimeError("Cannot downgrade while interview invitations exist")
    op.drop_table("interview_invitations")
