"use client";
// In-app deletion for an admin signed in with a passkey (TRD 12 SEC-203; D-195; IRB v0.2 D7).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { queryKeys } from "@/lib/queryKeys";
import { DELETION } from "@/lib/wording";
import * as api from "@/services/api";
import { ApiError } from "@/services/api";

const needsPasskey = (e: unknown) => e instanceof ApiError && e.status === 401;

function WithdrawForm() {
  const [code, setCode] = useState("");
  const [confirm, setConfirm] = useState("");
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const done = await api.deleteParticipantData(code.trim(), confirm.trim(), date || null);
      const rows = Object.values(done.row_counts).reduce((a, b) => a + b, 0);
      setMessage(DELETION.withdrawDone(done.resident_code, rows));
      setCode("");
      setConfirm("");
      setDate("");
    } catch (e) {
      if (needsPasskey(e)) setMessage(DELETION.needsPasskey);
      else if (e instanceof ApiError && e.status === 409) setMessage(DELETION.locked);
      else setMessage(DELETION.withdrawFailed);
    } finally {
      setBusy(false);
    }
  }

  const ready = code.trim() !== "" && confirm.trim() === code.trim();
  return (
    <form onSubmit={onSubmit} className="stack" noValidate>
      <h3>{DELETION.withdrawHeading}</h3>
      <p className="muted">{DELETION.withdrawIntro}</p>
      <label htmlFor="delete-code">{DELETION.code}</label>
      <input id="delete-code" value={code} onChange={(e) => setCode(e.target.value)} />
      <label htmlFor="delete-date">{DELETION.withdrawnOn}</label>
      <input id="delete-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
      <label htmlFor="delete-confirm">{DELETION.confirmCode}</label>
      <input id="delete-confirm" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      <div role="status">{message}</div>
      <button type="submit" className="btn" disabled={busy || !ready}>
        {DELETION.withdrawButton}
      </button>
    </form>
  );
}

function NonUserList() {
  const queryClient = useQueryClient();
  const list = useQuery({
    queryKey: queryKeys.nonUserCheckins(),
    queryFn: api.getNonUserCheckins,
    retry: false,
  });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const items = list.data?.items ?? [];

  if (list.error)
    return (
      <p role="status">
        {needsPasskey(list.error) ? DELETION.needsPasskey : DELETION.deleteFailed}
      </p>
    );

  function toggle(id: string) {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  }

  async function onDelete(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const done = await api.deleteNonUserCheckins([...selected]);
      setMessage(DELETION.deleteDone(done.deleted));
      setSelected(new Set());
      setConfirm("");
      await queryClient.invalidateQueries({ queryKey: queryKeys.nonUserCheckins() });
    } catch (e) {
      setMessage(needsPasskey(e) ? DELETION.needsPasskey : DELETION.deleteFailed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onDelete} className="stack" noValidate>
      <h3>{DELETION.nonUserHeading}</h3>
      <p className="muted">{DELETION.nonUserIntro}</p>
      {items.length === 0 ? (
        <p>{list.isLoading ? null : DELETION.nonUserNone}</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th scope="col">
                <input
                  type="checkbox"
                  aria-label={DELETION.selectAll}
                  checked={selected.size === items.length}
                  onChange={(e) =>
                    setSelected(
                      e.target.checked ? new Set(items.map((i) => i.raw_session_id)) : new Set(),
                    )
                  }
                />
              </th>
              <th scope="col">{DELETION.columns.when}</th>
              <th scope="col">{DELETION.columns.code}</th>
              <th scope="col">{DELETION.columns.device}</th>
              <th scope="col">{DELETION.columns.check}</th>
            </tr>
          </thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.raw_session_id}>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`${i.resident_code} ${i.timestamp_utc}`}
                    checked={selected.has(i.raw_session_id)}
                    onChange={() => toggle(i.raw_session_id)}
                  />
                </td>
                <td>{i.timestamp_utc.replace("T", " ").slice(0, 16)}</td>
                <td>{i.resident_code}</td>
                <td>{i.device_code}</td>
                <td>{i.speaker_check}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {items.length > 0 && (
        <>
          <label htmlFor="non-user-confirm">{DELETION.confirmWord}</label>
          <input
            id="non-user-confirm"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
          />
          <button
            type="submit"
            className="btn"
            disabled={busy || selected.size === 0 || confirm !== "DELETE"}
          >
            {DELETION.deleteButton}
          </button>
        </>
      )}
      <div role="status">{message}</div>
    </form>
  );
}

export function ParticipantDataSection() {
  return (
    <section className="panel stack" aria-labelledby="participant-data-heading">
      <h2 id="participant-data-heading">{DELETION.heading}</h2>
      <p className="muted">{DELETION.intro}</p>
      <WithdrawForm />
      <NonUserList />
    </section>
  );
}
