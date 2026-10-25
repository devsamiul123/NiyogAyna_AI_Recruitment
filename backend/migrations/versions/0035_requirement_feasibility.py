"""Add versioned requirement evidence and advisor snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0035_requirement_feasibility"
down_revision = "0034_interview_guest_access"
branch_labels = None
depends_on = None


def record_columns():
    return [sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade():
    op.create_table("feasibility_configurations", *record_columns(),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("job_version", sa.Integer(), nullable=False), sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("criteria", sa.JSON(), nullable=False))
    op.create_table("requirement_evidence", *record_columns(),
        sa.Column("configuration_id", sa.Uuid(), sa.ForeignKey("feasibility_configurations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cv_id", sa.Uuid(), sa.ForeignKey("application_cvs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False), sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("source", sa.JSON(), nullable=False), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("provider", sa.String(30), nullable=False), sa.Column("model", sa.String(200), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False), sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("result", sa.JSON()),
        sa.Column("error_message", sa.String(300)), sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("configuration_id", "cv_id"))
    op.create_index("ix_requirement_evidence_configuration_id", "requirement_evidence", ["configuration_id"])
    op.create_index("ix_requirement_evidence_cv_id", "requirement_evidence", ["cv_id"])
    op.create_table("feasibility_runs", *record_columns(),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False), sa.Column("pool", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("result", sa.JSON()), sa.Column("trace", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.String(300)), sa.Column("completed_at", sa.DateTime(timezone=True)))
    op.create_index("ix_feasibility_runs_job_id", "feasibility_runs", ["job_id"])


def downgrade():
    op.drop_table("feasibility_runs")
    op.drop_table("requirement_evidence")
    op.drop_table("feasibility_configurations")
