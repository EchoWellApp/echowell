"""Two narrow database functions for in-app deletion (D-195; TRD 12 SEC-203; IRB v0.2 D7).

The web app connects as `echowell_app`, which may not delete from the append-only tables. These
two SECURITY DEFINER functions, owned by `echowell_migrator`, are the only way it can: one
deletes every data row of one withdrawn participant (the residents row stays, stamped
`data_purged_at`), the other deletes chosen raw check-ins that the device's speaker check marked
`other` or `uncertain` outside a labelled two-speaker session. Each runs in the caller's
transaction with `echowell.allow_purge` set locally, so `reject_mutation()` lets only these
deletes through. EXECUTE is granted to `echowell_app` alone; who may call them (admin with a
passkey sign-in) and the dataset lock are enforced by the API.
"""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE FUNCTION purge_participant_data(p_resident_id uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  r residents%ROWTYPE;
  counts jsonb := '{}'::jsonb;
  n bigint;
BEGIN
  SELECT * INTO r FROM residents WHERE id = p_resident_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'unknown resident' USING ERRCODE = 'EW002'; END IF;
  IF r.status <> 'withdrawn' THEN
    RAISE EXCEPTION 'resident is not withdrawn' USING ERRCODE = 'EW002';
  END IF;
  IF r.data_purged_at IS NOT NULL THEN
    RAISE EXCEPTION 'resident already purged' USING ERRCODE = 'EW002';
  END IF;
  PERFORM set_config('echowell.allow_purge', 'on', true);
  DELETE FROM scores WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('scores', n);
  DELETE FROM cusum_state WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('cusum_state', n);
  DELETE FROM data_alerts WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('data_alerts', n);
  DELETE FROM alert_reviews
    WHERE alert_id IN (SELECT id FROM alerts WHERE resident_id = p_resident_id);
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('alert_reviews', n);
  DELETE FROM staff_notes WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('staff_notes', n);
  DELETE FROM alerts WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('alerts', n);
  DELETE FROM baselines WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('baselines', n);
  DELETE FROM day_ledger WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('day_ledger', n);
  DELETE FROM processed_sessions WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('processed_sessions', n);
  DELETE FROM epochs WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('epochs', n);
  DELETE FROM raw_sessions WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('raw_sessions', n);
  DELETE FROM device_assignments WHERE resident_id = p_resident_id;
  GET DIAGNOSTICS n = ROW_COUNT; counts := counts || jsonb_build_object('device_assignments', n);
  UPDATE residents SET data_purged_at = now() WHERE id = p_resident_id;
  PERFORM set_config('echowell.allow_purge', 'off', true);
  RETURN counts;
END
$$;

CREATE FUNCTION delete_non_user_sessions(p_ids uuid[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  n integer;
BEGIN
  PERFORM set_config('echowell.allow_purge', 'on', true);
  -- never processed since schema v0.2 (ING-060); older derived rows go first (scores cascade)
  DELETE FROM processed_sessions WHERE raw_session_id IN (
    SELECT rs.id FROM raw_sessions rs
    WHERE rs.id = ANY(p_ids) AND rs.speaker_check IN ('other', 'uncertain')
      AND coalesce(rs.session_type, 'routine') <> 'two_speaker');
  DELETE FROM raw_sessions rs
    WHERE rs.id = ANY(p_ids) AND rs.speaker_check IN ('other', 'uncertain')
      AND coalesce(rs.session_type, 'routine') <> 'two_speaker';
  GET DIAGNOSTICS n = ROW_COUNT;
  PERFORM set_config('echowell.allow_purge', 'off', true);
  RETURN n;
END
$$;

REVOKE ALL ON FUNCTION purge_participant_data(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION delete_non_user_sessions(uuid[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION purge_participant_data(uuid) TO echowell_app;
GRANT EXECUTE ON FUNCTION delete_non_user_sessions(uuid[]) TO echowell_app;
"""

DOWNGRADE = """
DROP FUNCTION delete_non_user_sessions(uuid[]);
DROP FUNCTION purge_participant_data(uuid);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
