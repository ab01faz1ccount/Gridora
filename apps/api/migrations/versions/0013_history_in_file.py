"""which history entries the stored file already contains (history_entries.in_file, .discarded)

Undoing a saved change and then restarting used to lose the undo: the workbook is rebuilt from the
saved file, which still holds the change. Now it is known which entries the file holds.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("in_file", "discarded"):
        op.add_column(
            "history_entries",
            sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False),
        )
    # Every entry up to the last save is in the file: an entry undone BEFORE a save has a seq above
    # last_saved_seq (the head of the active ones), so an undone one below it was undone afterwards.
    op.execute(
        "UPDATE history_entries SET in_file = true FROM workbooks "
        "WHERE history_entries.document_id = workbooks.id "
        "AND history_entries.seq <= workbooks.last_saved_seq"
    )


def downgrade() -> None:
    op.drop_column("history_entries", "discarded")
    op.drop_column("history_entries", "in_file")
