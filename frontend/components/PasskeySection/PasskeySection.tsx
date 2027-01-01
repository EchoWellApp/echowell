"use client";
// Sign-in protection: add or remove passkeys, show the recovery codes once (TRD 12 §4.3a; D-195).
import { startRegistration } from "@simplewebauthn/browser";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useAuth } from "@/lib/AuthProvider";
import { formatDateTimeShort } from "@/lib/format";
import { queryKeys } from "@/lib/queryKeys";
import { PASSKEY } from "@/lib/wording";
import * as api from "@/services/api";

export function PasskeySection() {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const queryClient = useQueryClient();
  const { acceptSession } = useAuth();
  const passkeys = useQuery({ queryKey: queryKeys.passkeys(), queryFn: api.getPasskeys });
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const list = passkeys.data ?? [];

  async function onAdd(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { options, challenge_token } = await api.passkeyRegistrationOptions();
      const credential = await startRegistration({
        optionsJSON: options as unknown as Parameters<typeof startRegistration>[0]["optionsJSON"],
      });
      const added = await api.addPasskey(credential, challenge_token, label.trim());
      // Before any other request: the password-only token is refused once protection is on.
      if (added.session) acceptSession(added.session);
      if (added.recovery_codes) setCodes(added.recovery_codes);
      setLabel("");
      await queryClient.invalidateQueries({ queryKey: queryKeys.passkeys() });
    } catch {
      setError(PASSKEY.addFailed);
    } finally {
      setBusy(false);
    }
  }

  async function onRemove(id: string) {
    if (!window.confirm(PASSKEY.removeConfirm)) return;
    await api.removePasskey(id);
    await queryClient.invalidateQueries({ queryKey: queryKeys.passkeys() });
  }

  return (
    <section className="panel stack" aria-labelledby="passkey-section-heading">
      <h2 id="passkey-section-heading">{PASSKEY.sectionHeading}</h2>
      <p className="muted">{PASSKEY.sectionIntro}</p>
      {codes ? (
        <div className="stack" role="region" aria-label={PASSKEY.codesHeading}>
          <h3>{PASSKEY.codesHeading}</h3>
          <p>{PASSKEY.codesIntro}</p>
          <ul data-testid="recovery-codes">
            {codes.map((c) => (
              <li key={c}>
                <code>{c}</code>
              </li>
            ))}
          </ul>
          <button type="button" className="btn" onClick={() => setCodes(null)}>
            {PASSKEY.codesDone}
          </button>
        </div>
      ) : (
        <>
          <p>{list.length ? PASSKEY.on : PASSKEY.none}</p>
          {list.length > 0 && (
            <ul>
              {list.map((p) => (
                <li key={p.id}>
                  {p.label} · {PASSKEY.lastUsed}{" "}
                  {p.last_used_at ? formatDateTimeShort(p.last_used_at, tz, null) : PASSKEY.never}{" "}
                  <button
                    type="button"
                    className="btn btn-secondary"
                    aria-label={`${PASSKEY.remove} ${p.label}`}
                    onClick={() => void onRemove(p.id)}
                  >
                    {PASSKEY.remove}
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={onAdd} className="stack" noValidate>
            <label htmlFor="passkey-label">{PASSKEY.label}</label>
            <input
              id="passkey-label"
              placeholder={PASSKEY.labelHint}
              maxLength={60}
              value={label}
              onChange={(e) => setLabel(e.target.value)}
            />
            <div role="alert">{error}</div>
            <button type="submit" className="btn" disabled={busy || !label.trim()}>
              {busy ? PASSKEY.adding : PASSKEY.add}
            </button>
          </form>
        </>
      )}
    </section>
  );
}
