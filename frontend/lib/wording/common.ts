// Copy shared by every page: app chrome, data bar, statuses, states, login (TRD 11 §4.1, §4.3.4,
// §4.9, §4.11, UX-400).
import { formatLocalDateRange } from "../format";
import type { Meta, UiStatus } from "../types";

/** Shown in every Summary note and the resident-list note until the PI approves (OQ-12, UX-164). */
export const CLINICAL_WORDING_APPROVED = false;
export const PI_MARKER = "[Final clinical wording: confirm with PI]";

export const BRAND = "EchoWell";
export const facilityLine = (meta: Meta) => `${meta.facility_name}, Assisted living`;

export const NO_AUDIO = "No audio is stored or played anywhere in EchoWell.";

/** Data bar text (UX-400). `window` is the 30-day window ending on the as-of date. */
export function dataBarText(
  meta: Meta | undefined,
  window: { from: string; to: string } | null,
): string {
  if (!meta || meta.pipeline_profile !== "test_v0_1" || !window) return NO_AUDIO;
  const period = formatLocalDateRange(window.from, window.to, { withYear: true });
  return `Test data only (${meta.data_source_label}, ${period}). No real residents. ${NO_AUDIO}`;
}

export const NAV = {
  label: "Main",
  residents: "Resident list",
  admissions: "New admissions",
  study: "Study team",
  admin: "Admin",
  signOut: "Sign out",
} as const;

/** Accessible name of the "Resident list" link with its badge (UX-018). */
export const residentListLinkName = (n: number) =>
  n > 0 ? `Resident list, ${n} ${n === 1 ? "alarm" : "alarms"} not reviewed` : "Resident list";

export const STATUS_LABEL: Record<UiStatus, string> = {
  changed: "Changed",
  needs_attention: "Needs attention",
  learning: "Learning",
  usual: "Usual",
};

export const STATUS_GLYPH: Record<UiStatus, string> = {
  changed: "▲",
  needs_attention: "!",
  learning: "○",
  usual: "●",
};

/** "▲ Changed", "! Needs attention", "○ Learning", "● Usual" (FE-092). */
export const statusLabel = (s: UiStatus) => `${STATUS_GLYPH[s]} ${STATUS_LABEL[s]}`;

/** Legend meaning texts (TRD 11 §4.3.4). */
export function statusMeaning(s: UiStatus, meta: Meta): string {
  switch (s) {
    case "changed":
      return "Their voice has moved away from their own usual. Check on them.";
    case "needs_attention":
      return "Not enough good check-ins to judge. Check the device or the routine.";
    case "learning":
      return `Still collecting the first ${meta.baseline_n} check-ins to learn their usual.`;
    case "usual":
      return "Within their own usual range.";
  }
}

// States (UX-200..UX-206, FE-035, FE-145)
export const loadingText = (panel: string) => `Loading ${panel}…`;
export const errorText = (panel: string) =>
  `Could not load ${panel}. Check your connection and try again.`;
export const TRY_AGAIN = "Try again";
export const referenceText = (id: string) => `Reference: ${id}`;
export const NO_ACCESS_INFO = "You do not have access to this information.";
export const NO_ACCESS_PAGE = "You do not have access to this page.";
export const BACK_TO_LIST = "← Resident list";
export const SOMETHING_WRONG = "Something went wrong on this page.";
export const RELOAD = "Reload";
export const PAGE_NOT_FOUND = "This page was not found.";
export const residentNotFound = (code: string) => `Resident ${code} was not found.`;
export const couldNotRefresh = (asOf: string) => `Could not refresh. Showing data as of ${asOf}.`;
export const SKIP_LINK = "Skip to main content";
/** TRD 03 NFR-142: shown when JavaScript is disabled. */
export const NOSCRIPT_TEXT = "This dashboard needs JavaScript enabled.";

/** Document titles (UX-229, FE-032). */
export const pageTitle = (page: string) => `${page} – EchoWell`;

// Login (UX-170..UX-176)
export const LOGIN = {
  heading: "EchoWell",
  intro: "Sign in to see voice check-ins",
  email: "Email",
  password: "Password",
  submit: "Sign in",
  submitting: "Signing in…",
  wrong: "Email or password is incorrect.",
  tooMany: "Too many sign-in attempts. Wait one minute and try again.",
  expired: "Your session has ended. Please sign in again.",
  idle: "You were signed out after 15 minutes without use. Please sign in again.",
  accounts: "Accounts are created by the EchoWell admin.",
  network: "Could not reach EchoWell. Check your connection and try again.",
} as const;

// Passkey step and sign-in protection (TRD 12 §4.3a; D-195).
export const PASSKEY = {
  stepHeading: "Confirm it's you",
  stepIntro: "Use your passkey. Your phone or computer will ask for its PIN, fingerprint or face.",
  usePasskey: "Use passkey",
  waiting: "Waiting for your device…",
  failed: "The passkey was not accepted. Try again, or use a recovery code.",
  useCode: "Use a recovery code instead",
  codeLabel: "Recovery code",
  codeSubmit: "Continue",
  codeWrong: "That recovery code is not valid or was already used.",
  cancel: "Cancel",
  sectionHeading: "Sign-in protection",
  sectionIntro:
    "A passkey adds a second step when you sign in: your phone or computer asks for its own PIN, fingerprint or face. Delete actions need it.",
  none: "No passkey yet. Sign-in uses your password only.",
  on: "Sign-in protection is on.",
  label: "Device name",
  labelHint: "For example Laptop or Phone",
  add: "Add passkey",
  adding: "Follow the prompt on your device…",
  addFailed: "The passkey was not added. Try again.",
  remove: "Remove",
  removeConfirm: "Remove this passkey? Removing the last one turns sign-in protection off.",
  lastUsed: "Last used",
  never: "never",
  codesHeading: "Your recovery codes",
  codesIntro:
    "Save these now; they are shown only once. Each works one time if you lose your device.",
  codesDone: "I saved them",
  unsupported: "This browser cannot use passkeys.",
} as const;

// In-app deletion (IRB D7 withdrawal and the weekly non-user deletion; D-195).
export const DELETION = {
  heading: "Participant data",
  intro:
    "Deleting needs a passkey sign-in. Deleted data cannot be recovered. Each deletion is recorded in the audit log by code only.",
  needsPasskey:
    "These actions need a passkey sign-in. Add a passkey under Sign-in protection, then sign out and sign in again.",
  withdrawHeading: "Withdraw a participant and delete their data",
  withdrawIntro:
    "Use when a participant withdraws and asks for their data to be deleted. Their code stays listed as withdrawn from study, with no data. Not possible after the dataset lock on April 23, 2027.",
  code: "Participant code",
  withdrawnOn: "Withdrawal date (if not already withdrawn)",
  confirmCode: "Type the participant code again to confirm",
  withdrawButton: "Withdraw and delete data",
  withdrawDone: (code: string, rows: number) =>
    `Deleted ${rows} records for ${code}. ${code} stays listed as withdrawn from study.`,
  withdrawFailed: "Nothing was deleted. Check the code and try again.",
  locked: "Not deleted: the dataset is locked or this participant was already deleted.",
  nonUserHeading: "Check-ins flagged as another person",
  nonUserIntro:
    "The device's speaker check thought these were not the enrolled participant. The IRB asks for them to be deleted at the weekly review, without being listened to. Labelled two-speaker sessions are never listed.",
  nonUserNone: "Nothing flagged.",
  selectAll: "Select all",
  confirmWord: "Type DELETE to confirm",
  deleteButton: "Delete selected",
  deleteDone: (n: number) => `Deleted ${n} check-ins.`,
  deleteFailed: "Nothing was deleted. Try again.",
  columns: { when: "When (UTC)", code: "Participant", device: "Device", check: "Speaker check" },
} as const;
