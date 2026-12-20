"use client";
// Email, password, Sign in (TRD 11 UX-170..UX-176, TRD 04 FE-050..FE-057, FE-066, FE-079).
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { safeNext } from "@/lib/auth";
import { useAuth } from "@/lib/AuthProvider";
import { LOGIN, PASSKEY } from "@/lib/wording";
import { ApiError } from "@/services/api";
import styles from "./LoginForm.module.css";

export interface LoginFormProps {
  next: string | null;
  reason: "expired" | null;
}

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return LOGIN.tooMany;
    if (error.status === 0 || error.status >= 500) return LOGIN.network;
  }
  return LOGIN.wrong;
}

function stepMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return LOGIN.tooMany;
    if (error.status === 0 || error.status >= 500) return LOGIN.network;
  }
  return fallback;
}

/** Second step for a user with a passkey (TRD 12 §4.3a): passkey, or a recovery code. */
export function PasskeyStep({ next, onCancel }: { next: string | null; onCancel(): void }) {
  const { verifyPasskey, verifyRecoveryCode } = useAuth();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [codeMode, setCodeMode] = useState(false);
  const [code, setCode] = useState("");

  async function run(action: () => Promise<void>, fallback: string) {
    setBusy(true);
    setError(null);
    try {
      await action();
      router.replace(safeNext(next));
    } catch (e) {
      setError(stepMessage(e, fallback));
      setBusy(false);
    }
  }

  function onCode(event: FormEvent) {
    event.preventDefault();
    void run(() => verifyRecoveryCode(code), PASSKEY.codeWrong);
  }

  return (
    <section className={`panel ${styles.panel}`} aria-labelledby="passkey-heading">
      <h1 id="passkey-heading" className={styles.heading}>
        {PASSKEY.stepHeading}
      </h1>
      <p className="muted">{PASSKEY.stepIntro}</p>
      {codeMode ? (
        <form onSubmit={onCode} className={styles.form} noValidate>
          <label htmlFor="recovery-code">{PASSKEY.codeLabel}</label>
          <input
            id="recovery-code"
            autoComplete="one-time-code"
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          <div role="alert" className={styles.error}>
            {error}
          </div>
          <button type="submit" className="btn" disabled={busy}>
            {PASSKEY.codeSubmit}
          </button>
        </form>
      ) : (
        <div className={styles.form}>
          <div role="alert" className={styles.error}>
            {error}
          </div>
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => void run(verifyPasskey, PASSKEY.failed)}
          >
            {busy ? PASSKEY.waiting : PASSKEY.usePasskey}
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              setError(null);
              setCodeMode(true);
            }}
          >
            {PASSKEY.useCode}
          </button>
        </div>
      )}
      <button type="button" className="btn btn-secondary" onClick={onCancel}>
        {PASSKEY.cancel}
      </button>
    </section>
  );
}

export function LoginForm({ next, reason }: LoginFormProps) {
  const { signIn, signOut } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [passkeyStep, setPasskeyStep] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { mfaRequired } = await signIn(email, password);
      if (mfaRequired) {
        setPasskeyStep(true);
        setBusy(false);
        return;
      }
      router.replace(safeNext(next));
    } catch (e) {
      setError(messageFor(e));
      setBusy(false);
    }
  }

  if (passkeyStep)
    return (
      <PasskeyStep
        next={next}
        onCancel={() => {
          setPasskeyStep(false);
          setPassword("");
          void signOut();
        }}
      />
    );

  return (
    <section className={`panel ${styles.panel}`} aria-labelledby="login-heading">
      <h1 id="login-heading" className={styles.heading}>
        {LOGIN.heading}
      </h1>
      <p className="muted">{LOGIN.intro}</p>
      {reason === "expired" && !error && (
        <p className={styles.notice} role="status">
          {LOGIN.expired}
        </p>
      )}
      <form onSubmit={onSubmit} className={styles.form} noValidate>
        <label htmlFor="login-email">{LOGIN.email}</label>
        <input
          id="login-email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <label htmlFor="login-password">{LOGIN.password}</label>
        <input
          id="login-password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <div role="alert" className={styles.error}>
          {error}
        </div>
        <button type="submit" className="btn" disabled={busy}>
          {busy ? LOGIN.submitting : LOGIN.submit}
        </button>
      </form>
      <p className="small muted">{LOGIN.accounts}</p>
    </section>
  );
}
