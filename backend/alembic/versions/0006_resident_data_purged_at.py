"""Keep a purged resident as "withdrawn from study" with no data.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-20

IRB v0.2 D7 (Spring 2027 student home testbed): a participant who withdraws may ask for their
data to be deleted until the dataset lock. `purge-resident` now deletes every data row of the
resident but keeps the `residents` row, marked withdrawn, with the time of the purge in
`data_purged_at`. The pipeline never loads a purged resident, so no day-ledger rows come back.
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE residents
  ADD COLUMN data_purged_at timestamptz,
  ADD CONSTRAINT residents_data_purged_ck CHECK (data_purged_at IS NULL OR status = 'withdrawn');
"""

DOWNGRADE = """
ALTER TABLE residents
  DROP CONSTRAINT residents_data_purged_ck,
  DROP COLUMN data_purged_at;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
