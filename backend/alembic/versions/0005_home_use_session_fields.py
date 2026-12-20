"""Schema v0.2: optional home-use session fields on raw_sessions.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-20

Spring 2027 student home testbed (IRB v0.2; TRD 10 §4.4a). A device may send five optional
fields with `schema_version` "0.2": the kind of session, who was talking in a labelled
two-speaker session, the on-device speaker check and its score, and the signal-to-noise ratio.
All five columns are nullable, so every v0.1 row stays valid and nothing is backfilled. Only
routine check-ins whose speaker check is `match` or absent are processed by the engine; every
other row is stored for engineering analysis and never enters a baseline, score or alert
(`backend/services/session_kind.py`). `supported_schema_versions` gains "0.2".
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE raw_sessions
  ADD COLUMN session_type text,
  ADD COLUMN speaker_label text,
  ADD COLUMN speaker_check text,
  ADD COLUMN speaker_score double precision,
  ADD COLUMN snr_db double precision,
  ADD CONSTRAINT raw_sessions_session_type_ck CHECK (session_type IS NULL OR session_type IN
    ('routine', 'activation_test', 'acoustic_test', 'two_speaker', 'commissioning')),
  ADD CONSTRAINT raw_sessions_speaker_label_ck CHECK (speaker_label IS NULL OR
    (speaker_label IN ('A', 'B') AND session_type = 'two_speaker')),
  ADD CONSTRAINT raw_sessions_speaker_check_ck CHECK (speaker_check IS NULL OR speaker_check IN
    ('match', 'other', 'uncertain', 'not_run')),
  ADD CONSTRAINT raw_sessions_speaker_score_ck CHECK (speaker_score IS NULL OR
    speaker_score BETWEEN 0 AND 1);
UPDATE config_parameters SET value = '["0.1", "0.2"]'::jsonb
  WHERE key = 'supported_schema_versions' AND value = '["0.1"]'::jsonb;
"""

DOWNGRADE = """
UPDATE config_parameters SET value = '["0.1"]'::jsonb
  WHERE key = 'supported_schema_versions' AND value = '["0.1", "0.2"]'::jsonb;
ALTER TABLE raw_sessions
  DROP CONSTRAINT raw_sessions_speaker_score_ck,
  DROP CONSTRAINT raw_sessions_speaker_check_ck,
  DROP CONSTRAINT raw_sessions_speaker_label_ck,
  DROP CONSTRAINT raw_sessions_session_type_ck,
  DROP COLUMN snr_db,
  DROP COLUMN speaker_score,
  DROP COLUMN speaker_check,
  DROP COLUMN speaker_label,
  DROP COLUMN session_type;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
