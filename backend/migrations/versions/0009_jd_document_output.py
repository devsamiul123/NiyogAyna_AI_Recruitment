from alembic import op
import sqlalchemy as sa

revision = "0009_jd_document_output"
down_revision = "0008_job_revisions"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("job_versions") as batch:
        batch.add_column(sa.Column("missing_information", sa.JSON()))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM job_versions WHERE schema_version >= 2")):
        raise RuntimeError("Cannot downgrade while document JD versions exist; preserve their recommendations and history")
    with op.batch_alter_table("job_versions") as batch:
        batch.drop_column("missing_information")
