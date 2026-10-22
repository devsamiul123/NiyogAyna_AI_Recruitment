from alembic import op
import sqlalchemy as sa

revision = "0026_office_review_batches"
down_revision = "0025_candidate_assessments"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("office_calendar", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("settings", sa.JSON(), nullable=False))
    table = sa.table("office_calendar", sa.column("id", sa.Integer()), sa.column("version", sa.Integer()), sa.column("settings", sa.JSON()))
    op.bulk_insert(table, [{"id": 1, "version": 0, "settings": {"enabled": False, "timezone": "Asia/Dhaka", "range_start": None, "range_end": None, "week": [], "holidays": []}}])
    op.create_table("review_batches", sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False), sa.Column("status", sa.String(20), nullable=False), sa.Column("settings", sa.JSON(), nullable=False))
    op.create_index("ix_review_batches_job_id", "review_batches", ["job_id"])
    op.create_table("review_items", sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("review_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("interview_id", sa.Uuid(), sa.ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True), sa.Column("error_message", sa.String(300), nullable=True), sa.UniqueConstraint("batch_id", "interview_id"))
    op.create_index("ix_review_items_batch_id", "review_items", ["batch_id"])
    op.create_index("ix_review_items_interview_id", "review_items", ["interview_id"])
    op.execute("UPDATE interview_audio_chunks SET status='discarded', audio=NULL, result='[]', error_message='Recognition failed; audio automatically discarded. Transcript has a gap.' WHERE status='failed'")


def downgrade():
    op.drop_table("review_items")
    op.drop_table("review_batches")
    op.drop_table("office_calendar")
