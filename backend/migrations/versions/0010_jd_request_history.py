from alembic import op
import sqlalchemy as sa

revision = "0010_jd_request_history"
down_revision = "0009_jd_document_output"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("jd_details", sa.JSON()))
    with op.batch_alter_table("ai_jobs") as batch:
        batch.add_column(sa.Column("result_version", sa.Integer()))
    jobs = sa.table("jobs", sa.column("id", sa.Uuid()), sa.column("current_version", sa.Integer()), sa.column("jd_details", sa.JSON()))
    versions = sa.table("job_versions", sa.column("job_id", sa.Uuid()), sa.column("version", sa.Integer()),
                        sa.column("ai_job_id", sa.Uuid()), sa.column("status", sa.String()),
                        sa.column("provider", sa.String()), sa.column("model", sa.String()),
                        sa.column("schema_version", sa.Integer()), sa.column("created_at", sa.DateTime(timezone=True)),
                        sa.column("sections", sa.JSON()), sa.column("missing_information", sa.JSON()), sa.column("sources", sa.JSON()))
    requests = sa.table("ai_jobs", sa.column("id", sa.Uuid()), sa.column("result_version", sa.Integer()))
    connection = op.get_bind()
    rows = connection.execute(sa.select(versions).join(jobs, sa.and_(jobs.c.id == versions.c.job_id, jobs.c.current_version == versions.c.version))).mappings().all()
    for row in rows:
        details = {key: row[key] for key in ["provider", "model", "schema_version", "sections", "missing_information", "sources"]}
        details["created_at"] = row["created_at"].isoformat() if row["created_at"] else None
        connection.execute(jobs.update().where(jobs.c.id == row["job_id"]).values(jd_details=details))
    for row in connection.execute(sa.select(versions.c.ai_job_id, versions.c.version).where(versions.c.ai_job_id.is_not(None), versions.c.status == "accepted")):
        connection.execute(requests.update().where(requests.c.id == row.ai_job_id).values(result_version=row.version))


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT COUNT(*) FROM jobs WHERE current_version > 0 AND NOT EXISTS (SELECT 1 FROM job_versions WHERE job_versions.job_id = jobs.id AND job_versions.version = jobs.current_version)")):
        raise RuntimeError("Cannot downgrade after request-only JD updates; preserve the latest document and request history")
    if connection.scalar(sa.text("SELECT COUNT(*) FROM ai_jobs WHERE result_version IS NOT NULL AND NOT EXISTS (SELECT 1 FROM job_versions WHERE job_versions.ai_job_id = ai_jobs.id AND job_versions.version = ai_jobs.result_version)")):
        raise RuntimeError("Cannot downgrade after request-only JD updates; preserve request history")
    with op.batch_alter_table("ai_jobs") as batch:
        batch.drop_column("result_version")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("jd_details")
