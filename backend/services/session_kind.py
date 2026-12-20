"""Which stored sessions the analytics engine may see (TRD 10 §4.4a; IRB v0.2, Spring 2027
student home testbed).

A baseline is a person's normal, so only routine check-ins of the enrolled person count. Test
sessions (activation, acoustic, two-speaker, commissioning playback) are kept in `raw_sessions`
for engineering analysis but never processed, so they never enter a baseline, score, alert,
day ledger or screen. A routine check-in whose on-device speaker check says `other` or
`uncertain` is also kept out: it is probably not the enrolled person. Rows without these fields
(schema v0.1) are routine check-ins with no speaker check, exactly as before.
"""

from __future__ import annotations

from typing import Protocol

NOT_SCORED_OUTCOME = "not_scored"


class _HasKind(Protocol):
    @property
    def session_type(self) -> str | None: ...

    @property
    def speaker_check(self) -> str | None: ...


def not_scored_reason(row: _HasKind) -> str | None:
    """None if the engine processes the row, else the plain-language reason it does not."""
    kind = row.session_type
    if kind is not None and kind != "routine":
        return f"test session ({kind}): stored for engineering analysis, never scored"
    if row.speaker_check in ("other", "uncertain"):
        return f"speaker check {row.speaker_check}: possibly not the enrolled person, never scored"
    return None


def is_scorable(row: _HasKind) -> bool:
    return not_scored_reason(row) is None


__all__ = ["NOT_SCORED_OUTCOME", "is_scorable", "not_scored_reason"]
