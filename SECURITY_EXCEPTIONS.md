# Security exceptions

Time-boxed waivers for a `security-audit` failure on an unchanged dependency (TRD 16 CIC-072, TRD 13 TST-136,
FEAT-078-FR-18). A waiver lasts at most 7 days, references a tracking issue, and is applied by `scripts/ci/audit_gate.py`,
which the `security-audit` job runs for pip and npm: a row counts only until its `Expires` date, after which the
gate fails again. Remove the row and the ignore entry when the fix is merged or the
waiver expires, whichever comes first. Patch deadlines: critical within 7 days, high within 30 days (TRD 12
SEC-156).

| Advisory | Package and version | Severity | Ignore entry | Tracking issue | Added | Expires | Approved by |
|---|---|---|---|---|---|---|---|

No active waivers. The three D-159 rows (next 14.2.35, its bundled postcss, starlette 0.46.2) were removed on 20 Dec 2026, after the major upgrades of D-105 were merged: Next.js 15 (#80) and 16 (#85), FastAPI 0.168.3 with Starlette 1.11.2 (#86). On that date `audit_gate.py` reported 0 advisories for both npm and pip.
