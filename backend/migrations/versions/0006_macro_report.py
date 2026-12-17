"""Store the structured macroeconomic report beside the legacy macro fields."""

from alembic import op
import sqlalchemy as sa


revision = "0006_macro_report"
down_revision = "0005_analysis_macro_link"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("macro_executions") as batch_op:
        batch_op.add_column(sa.Column("report", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("macro_executions") as batch_op:
        batch_op.drop_column("report")
