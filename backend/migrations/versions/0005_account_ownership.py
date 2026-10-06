from alembic import op
import sqlalchemy as sa

revision = "0005_account_ownership"
down_revision = "0004_ai_jobs"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("owner_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_jobs_owner_id_users", "users", ["owner_id"], ["id"])
        batch.create_index("ix_jobs_owner_id", ["owner_id"])
    with op.batch_alter_table("candidates") as batch:
        batch.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_candidates_user_id_users", "users", ["user_id"], ["id"])
        batch.create_index("ix_candidates_user_id", ["user_id"])
    op.create_table("worker_heartbeats", sa.Column("name", sa.String(30), primary_key=True),
                    sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False))

def downgrade():
    op.drop_table("worker_heartbeats")
    with op.batch_alter_table("candidates") as batch:
        batch.drop_index("ix_candidates_user_id")
        batch.drop_constraint("fk_candidates_user_id_users", type_="foreignkey")
        batch.drop_column("user_id")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_index("ix_jobs_owner_id")
        batch.drop_constraint("fk_jobs_owner_id_users", type_="foreignkey")
        batch.drop_column("owner_id")
