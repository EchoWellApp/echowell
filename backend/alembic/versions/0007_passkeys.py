"""Passkeys as the second login factor, plus one-time recovery codes.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-20

TRD 12 §4.3a (decision D-195): a user may add passkeys (WebAuthn credentials; the device asks
for its own PIN, fingerprint or face). Once a user has a passkey, `users.mfa_enabled` is true and
every request except signing in with the passkey needs a token that carries the passkey step.
Recovery codes are stored only as SHA-256 hashes and each works once.
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE users ADD COLUMN mfa_enabled boolean NOT NULL DEFAULT false;

CREATE TABLE user_passkeys (
  id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id        uuid        NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  credential_id  bytea       NOT NULL,
  public_key     bytea       NOT NULL,
  sign_count     bigint      NOT NULL DEFAULT 0,
  label          text        NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  last_used_at   timestamptz,
  CONSTRAINT user_passkeys_credential_id_uq UNIQUE (credential_id),
  CONSTRAINT user_passkeys_sign_count_ck CHECK (sign_count >= 0),
  CONSTRAINT user_passkeys_label_ck CHECK (char_length(label) BETWEEN 1 AND 60)
);
CREATE INDEX user_passkeys_user_idx ON user_passkeys (user_id);

CREATE TABLE user_recovery_codes (
  id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    uuid        NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  code_hash  text        NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  used_at    timestamptz,
  CONSTRAINT user_recovery_codes_hash_uq UNIQUE (code_hash),
  CONSTRAINT user_recovery_codes_hash_ck CHECK (code_hash ~ '^[0-9a-f]{64}$')
);
CREATE INDEX user_recovery_codes_user_idx ON user_recovery_codes (user_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON user_passkeys TO echowell_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON user_recovery_codes TO echowell_app;
"""

DOWNGRADE = """
DROP TABLE user_recovery_codes;
DROP TABLE user_passkeys;
ALTER TABLE users DROP COLUMN mfa_enabled;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
