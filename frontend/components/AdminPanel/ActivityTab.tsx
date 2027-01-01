"use client";
// Activity record tab: who signed in, changed, exported or deleted something
// (TRD 11 UX-231, TRD 12 SEC-105). Read only.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { QueryState } from "@/components/SectionState/SectionState";
import { formatAsOf } from "@/lib/format";
import { queryKeys } from "@/lib/queryKeys";
import type { ActivityKind, ActivityList } from "@/lib/types";
import {
  ACTIVITY,
  ACTIVITY_KINDS,
  ADMIN_NO_VALUE,
  activityAction,
  activityDetails,
} from "@/lib/wording";
import * as api from "@/services/api";
import { ApiError } from "@/services/api";
import styles from "./AdminPanel.module.css";

export const PAGE_SIZE = 50;
type Entry = ActivityList["items"][number];

/** A failed sign-in has no user yet, so the e-mail that was typed is shown instead. */
function who(entry: Entry): string {
  const typed = entry.action === "auth.login.failed" ? entry.details["email"] : null;
  return entry.actor_name ?? (typeof typed === "string" ? typed : ACTIVITY.system);
}

function details(entry: Entry): string {
  return activityDetails(entry.details) || ADMIN_NO_VALUE;
}

export function ActivityTab() {
  const [kind, setKind] = useState<ActivityKind>("people");
  const [offset, setOffset] = useState(0);
  const list = useQuery({
    queryKey: queryKeys.adminActivity(kind, offset),
    queryFn: () => api.listActivity(kind, offset, PAGE_SIZE),
    retry: false,
  });

  if (list.error instanceof ApiError && list.error.status === 401)
    return <p role="status">{ACTIVITY.needsPasskey}</p>;

  const data = list.data;
  const last = data ? Math.min(offset + PAGE_SIZE, data.total) : 0;
  return (
    <div className="stack">
      <p className="muted">{ACTIVITY.intro}</p>
      <div className={styles.field}>
        <label htmlFor="activity-kind">{ACTIVITY.show}</label>
        <select
          id="activity-kind"
          className={styles.input}
          value={kind}
          onChange={(e) => {
            setKind(e.target.value as ActivityKind);
            setOffset(0);
          }}
        >
          {Object.entries(ACTIVITY_KINDS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <QueryState
        panel={ACTIVITY.panel}
        isPending={list.isPending}
        error={list.error}
        refetch={list.refetch}
      />
      {data && data.items.length === 0 && <p className="small muted">{ACTIVITY.empty}</p>}
      {data && data.items.length > 0 && (
        <>
          {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- scroll container (UX-243) */}
          <div className="scroll-x" tabIndex={0} role="region" aria-label={ACTIVITY.tableName}>
            <table className={styles.table}>
              <thead>
                <tr>
                  {Object.values(ACTIVITY.columns).map((name) => (
                    <th key={name} scope="col">
                      {name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.items.map((entry) => (
                  <tr key={entry.id}>
                    <td>{formatAsOf(entry.occurred_at, data.meta.facility_tz)}</td>
                    <td>{who(entry)}</td>
                    <td>{activityAction(entry.action)}</td>
                    <td>{entry.subject ?? ADMIN_NO_VALUE}</td>
                    <td>{details(entry)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className={styles.inline}>
            <button
              type="button"
              className="btn"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              {ACTIVITY.newer}
            </button>
            <button
              type="button"
              className="btn"
              disabled={last >= data.total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              {ACTIVITY.older}
            </button>
            <p aria-live="polite">{ACTIVITY.range(offset + 1, last, data.total)}</p>
          </div>
        </>
      )}
    </div>
  );
}
