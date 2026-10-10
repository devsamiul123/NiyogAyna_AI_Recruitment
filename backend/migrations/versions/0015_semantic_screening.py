from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0015_semantic_screening"
down_revision = "0014_cv_processing_phases"
branch_labels = None
depends_on = None


def records():
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def job_id():
    return sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)


def cv_id():
    return sa.Column("cv_id", sa.Uuid(), sa.ForeignKey("application_cvs.id", ondelete="CASCADE"), nullable=False)


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    with op.batch_alter_table("application_cvs") as batch:
        batch.add_column(sa.Column("screening_revision", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("screening_contact", sa.JSON()))
    op.create_table(
        "cv_vector_documents",
        *records(),
        cv_id(),
        job_id(),
        sa.Column("cv_revision", sa.Integer(), nullable=False),
        sa.Column("model_signature", sa.String(64), nullable=False),
        sa.UniqueConstraint("cv_id")
    )
    op.create_index("ix_cv_vector_documents_job_id", "cv_vector_documents", ["job_id"])
    op.create_table(
        "cv_vector_chunks",
        *records(),
        sa.Column(
            "document_id", sa.Uuid(), sa.ForeignKey("cv_vector_documents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("location", sa.String(150), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(768).with_variant(sa.JSON(), "sqlite"), nullable=False)
    )
    op.create_index("ix_cv_vector_chunks_document_id", "cv_vector_chunks", ["document_id"])
    op.create_table(
        "semantic_searches",
        *records(),
        job_id(),
        sa.Column("job_version", sa.Integer(), nullable=False),
        sa.Column("embedding_model", sa.String(200), nullable=False),
        sa.Column("model_signature", sa.String(64)),
        sa.Column("requirements", sa.JSON(), nullable=False),
        sa.Column("query_vectors", sa.JSON()),
        sa.Column("focus", sa.String(1000), nullable=False),
        sa.Column("match_threshold", sa.Float(), nullable=False),
        sa.Column("close_threshold", sa.Float(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(300)),
        sa.Column("completed_at", sa.DateTime(timezone=True))
    )
    op.create_index("ix_semantic_searches_job_id", "semantic_searches", ["job_id"])
    op.create_table(
        "semantic_matches",
        *records(),
        sa.Column("search_id", sa.Uuid(), sa.ForeignKey("semantic_searches.id", ondelete="CASCADE"), nullable=False),
        cv_id(),
        sa.Column("cv_revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("label", sa.String(20)),
        sa.Column("similarity", sa.Float()),
        sa.Column("coverage", sa.JSON()),
        sa.Column("error_message", sa.String(300)),
        sa.UniqueConstraint("search_id", "cv_id")
    )
    op.create_index("ix_semantic_matches_search_id", "semantic_matches", ["search_id"])
    op.create_index("ix_semantic_matches_cv_id", "semantic_matches", ["cv_id"])
    op.create_table(
        "cv_scoring_batches",
        *records(),
        job_id(),
        sa.Column("search_id", sa.Uuid(), sa.ForeignKey("semantic_searches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_version", sa.Integer(), nullable=False),
        sa.Column("job_snapshot", sa.JSON(), nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("provider", sa.String(30), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True))
    )
    op.create_index("ix_cv_scoring_batches_job_id", "cv_scoring_batches", ["job_id"])
    op.create_table(
        "cv_scoring_items",
        *records(),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("cv_scoring_batches.id", ondelete="CASCADE"), nullable=False),
        cv_id(),
        sa.Column("cv_revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("match_snapshot", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("error_message", sa.String(300)),
        sa.UniqueConstraint("batch_id", "cv_id")
    )
    op.create_index("ix_cv_scoring_items_batch_id", "cv_scoring_items", ["batch_id"])
    op.create_index("ix_cv_scoring_items_cv_id", "cv_scoring_items", ["cv_id"])


def downgrade():
    connection = op.get_bind()
    if (
        connection.scalar(sa.text("SELECT COUNT(*) FROM semantic_searches"))
        or connection.scalar(sa.text("SELECT COUNT(*) FROM cv_vector_documents"))
        or connection.scalar(
            sa.text(
                "SELECT COUNT(*) FROM application_cvs WHERE screening_contact IS NOT NULL AND CAST(screening_contact AS TEXT) != 'null'"
            )
        )
    ):
        raise RuntimeError("Cannot downgrade while screening data exists")
    for table in [
        "cv_scoring_items",
        "cv_scoring_batches",
        "semantic_matches",
        "semantic_searches",
        "cv_vector_chunks",
        "cv_vector_documents",
    ]:
        op.drop_table(table)
    with op.batch_alter_table("application_cvs") as batch:
        batch.drop_column("screening_contact")
        batch.drop_column("screening_revision")
