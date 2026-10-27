"""Record job workspace actions for a unified job history."""
from alembic import op
import sqlalchemy as sa

revision = "0038_job_workspace_history"
down_revision = "0037_assemblyai_transcription"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("job_workspace_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("summary", sa.String(160), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False))
    op.create_index("ix_job_workspace_events_job_id", "job_workspace_events", ["job_id"])


def downgrade():
    op.drop_index("ix_job_workspace_events_job_id", table_name="job_workspace_events")
    op.drop_table("job_workspace_events")
