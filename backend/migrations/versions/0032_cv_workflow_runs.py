from alembic import op
import sqlalchemy as sa

revision = "0032_cv_workflow_runs"
down_revision = "0031_review_workflow_steps"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("cv_workflow_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("error_message", sa.String(300)),
        sa.Column("completed_at", sa.DateTime(timezone=True)))
    op.create_index("ix_cv_workflow_runs_job_id", "cv_workflow_runs", ["job_id"])


def downgrade():
    op.drop_table("cv_workflow_runs")
