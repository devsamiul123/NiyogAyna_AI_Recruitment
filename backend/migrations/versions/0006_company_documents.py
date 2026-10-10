from alembic import op
import sqlalchemy as sa

revision = "0006_company_documents"
down_revision = "0005_account_ownership"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("company_documents",
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
                    sa.Column("scope", sa.String(60), nullable=False),
                    sa.Column("uploaded_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
                    sa.Column("filename", sa.String(180), nullable=False),
                    sa.Column("file_type", sa.String(10), nullable=False),
                    sa.Column("size_bytes", sa.Integer(), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False),
                    sa.Column("progress", sa.Integer(), nullable=False),
                    sa.Column("chunk_count", sa.Integer(), nullable=False),
                    sa.Column("error_message", sa.String(200)))
    op.create_index("ix_company_documents_scope", "company_documents", ["scope"])
    op.create_index("ix_company_documents_uploaded_by", "company_documents", ["uploaded_by"])
    op.create_table("document_chunks",
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
                    sa.Column("document_id", sa.Uuid(), sa.ForeignKey("company_documents.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("position", sa.Integer(), nullable=False),
                    sa.Column("location", sa.String(60), nullable=False),
                    sa.Column("text", sa.Text(), nullable=False),
                    sa.Column("terms", sa.JSON(), nullable=False),
                    sa.UniqueConstraint("document_id", "position"))
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])


def downgrade():
    op.drop_table("document_chunks")
    op.drop_table("company_documents")
