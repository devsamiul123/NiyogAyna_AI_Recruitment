from alembic import op
import sqlalchemy as sa

revision = "0014_cv_processing_phases"
down_revision = "0013_cv_workspace"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("application_cvs") as batch:
        batch.add_column(sa.Column("text_status", sa.String(20), nullable=False, server_default="stored"))
        batch.add_column(sa.Column("analysis_status", sa.String(20), nullable=False, server_default="pending"))
        batch.add_column(sa.Column("synthetic_details", sa.JSON()))
    with op.batch_alter_table("cv_extraction_batches") as batch:
        batch.add_column(sa.Column("operation", sa.String(20), nullable=False, server_default="legacy"))
        batch.add_column(sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="120"))
        batch.add_column(sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"))
    connection = op.get_bind()
    cvs = sa.table("application_cvs", sa.column("id", sa.Uuid()), sa.column("sections", sa.JSON()),
                   sa.column("profile", sa.JSON()), sa.column("status"), sa.column("stage"),
                   sa.column("text_status"), sa.column("analysis_status"), sa.column("progress", sa.Integer()))
    for row in connection.execute(sa.select(cvs)).mappings().all():
        text_status = "ready" if row["sections"] else "failed" if row["status"] == "failed" else "stored"
        analysis_status = "ready" if row["profile"] else "failed" if row["status"] == "failed" and row["sections"] else "pending"
        status = "ready" if row["profile"] else "failed" if "failed" in (text_status, analysis_status) else "text_ready" if row["sections"] else "stored"
        connection.execute(cvs.update().where(cvs.c.id == row["id"]).values(text_status=text_status, analysis_status=analysis_status,
                           status=status, stage="complete" if status in {"ready", "text_ready"} else status, progress=100 if row["sections"] else 0))
    op.execute("UPDATE cv_extraction_items SET status = 'cancelled', stage = 'cancelled', progress = 100 WHERE status IN ('queued', 'running')")
    op.execute("UPDATE cv_extraction_batches SET status = 'cancelled', completed_at = CURRENT_TIMESTAMP WHERE status IN ('queued', 'running')")


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT COUNT(*) FROM cv_extraction_batches WHERE operation <> 'legacy'")) or connection.scalar(sa.text("SELECT COUNT(*) FROM application_cvs WHERE synthetic_details IS NOT NULL OR text_status <> 'stored' OR analysis_status <> 'pending'")):
        raise RuntimeError("Cannot downgrade while CV workspace data exists")
    with op.batch_alter_table("cv_extraction_batches") as batch:
        for name in ["operation", "timeout_seconds", "max_attempts"]:
            batch.drop_column(name)
    with op.batch_alter_table("application_cvs") as batch:
        for name in ["text_status", "analysis_status", "synthetic_details"]:
            batch.drop_column(name)
