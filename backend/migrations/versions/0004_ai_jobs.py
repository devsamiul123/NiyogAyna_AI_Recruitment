from alembic import op
import sqlalchemy as sa

revision = "0004_ai_jobs"
down_revision = "0003_admin_registration"
branch_labels = None
depends_on = None

def record_columns():
    return [sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]

def upgrade():
    op.create_table(
        "ai_jobs", *record_columns(),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False), sa.Column("model", sa.String(200), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False), sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("result", sa.Text()), sa.Column("error_code", sa.String(40)), sa.Column("error_message", sa.String(300)),
        sa.Column("next_retry_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('queued', 'running', 'retry_wait', 'succeeded', 'failed')", name=op.f("ck_ai_jobs_ai_job_status")),
        sa.CheckConstraint("progress >= 0 AND progress <= 100", name=op.f("ck_ai_jobs_ai_job_progress")),
    )
    op.create_index("ix_ai_jobs_owner_id", "ai_jobs", ["owner_id"])
    op.create_index("ix_ai_jobs_status", "ai_jobs", ["status"])
    op.create_table(
        "ai_job_events", *record_columns(),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("ai_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False), sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(300), nullable=False),
    )
    op.create_index("ix_ai_job_events_job_id", "ai_job_events", ["job_id"])

def downgrade():
    op.drop_table("ai_job_events")
    op.drop_table("ai_jobs")
