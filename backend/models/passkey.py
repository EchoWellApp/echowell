"""ORM models UserPasskey and UserRecoveryCode (migration 0007; TRD 12 §4.3a, D-195)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class UserPasskey(Base):
    """`user_passkeys`: one WebAuthn credential of a dashboard user."""

    __tablename__ = "user_passkeys"
    __table_args__ = (
        UniqueConstraint("credential_id", name="user_passkeys_credential_id_uq"),
        CheckConstraint("sign_count >= 0", name="user_passkeys_sign_count_ck"),
        CheckConstraint("char_length(label) BETWEEN 1 AND 60", name="user_passkeys_label_ck"),
        Index("user_passkeys_user_idx", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    credential_id: Mapped[bytes] = mapped_column(LargeBinary(), nullable=False)
    public_key: Mapped[bytes] = mapped_column(LargeBinary(), nullable=False)
    sign_count: Mapped[int] = mapped_column(BigInteger(), server_default=text("0"), nullable=False)
    label: Mapped[str] = mapped_column(Text(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserRecoveryCode(Base):
    """`user_recovery_codes`: SHA-256 of a one-time recovery code."""

    __tablename__ = "user_recovery_codes"
    __table_args__ = (
        UniqueConstraint("code_hash", name="user_recovery_codes_hash_uq"),
        CheckConstraint("code_hash ~ '^[0-9a-f]{64}$'", name="user_recovery_codes_hash_ck"),
        Index("user_recovery_codes_user_idx", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    code_hash: Mapped[str] = mapped_column(Text(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
