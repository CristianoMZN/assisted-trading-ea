"""Store the evidence of the web research that produced a macro report."""

from alembic import op
import sqlalchemy as sa


revision = "0007_macro_research_evidence"
down_revision = "0006_macro_report"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("macro_executions") as batch_op:
        batch_op.add_column(sa.Column("research", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("macro_executions") as batch_op:
        batch_op.drop_column("research")
