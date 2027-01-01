// req: UX-231, TRD 12 SEC-105
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import type { ActivityList } from "@/lib/types";
import { activityAction, activityDetails } from "@/lib/wording";
import pipelineRuns from "@/tests/fixtures/ds07/pipeline-runs.json";
import { API, problem } from "@/tests/msw/handlers";
import { server } from "@/tests/msw/server";
import { withQuery } from "@/tests/support/render";
import { ActivityTab } from "./ActivityTab";

type Entry = ActivityList["items"][number];
const entry = (id: number, over: Partial<Entry>): Entry => ({
  id,
  occurred_at: "2026-10-30T20:00:00Z",
  actor_type: "user",
  actor_name: "admin@example.com",
  action: "auth.logout",
  subject: null,
  details: {},
  ...over,
});

let asked: string[];
function respond(items: Entry[], total = items.length) {
  server.use(
    http.get(`${API}/audit-logs`, ({ request }) => {
      const q = new URL(request.url).searchParams;
      asked.push(`${q.get("kind")} ${q.get("offset")}`);
      return HttpResponse.json({
        meta: pipelineRuns.meta,
        items,
        total,
        limit: 50,
        offset: Number(q.get("offset")),
      });
    }),
  );
}
const cells = (row: HTMLElement) =>
  within(row)
    .getAllByRole("cell")
    .map((c) => c.textContent);

describe("Activity record", () => {
  beforeEach(() => {
    asked = [];
  });

  it("says in plain words who did what, and that page views are not recorded", async () => {
    respond([
      entry(3, {
        action: "resident.purged",
        subject: "R08",
        details: { resident_code: "R08", row_counts: { raw_sessions: 4 } },
      }),
      entry(2, {
        actor_type: "system",
        actor_name: null,
        action: "auth.login.failed",
        details: { email: "typed@example.com", reason: "invalid_credentials" },
      }),
      entry(1, { actor_type: "system", actor_name: null, action: "pipeline.run.finished" }),
    ]);
    withQuery(<ActivityTab />);
    const rows = within(await screen.findByRole("table")).getAllByRole("row");
    const when = "Oct 30, 2026, 3:00 PM CT";
    expect(cells(rows[1]!)).toEqual([
      when,
      "admin@example.com",
      "Deleted a resident's data",
      "R08",
      "row counts: raw sessions 4",
    ]);
    expect(cells(rows[2]!)).toEqual([
      when,
      "typed@example.com",
      "Failed sign-in",
      "—",
      "reason: invalid credentials",
    ]);
    expect(cells(rows[3]!)[1]).toBe("EchoWell (automatic)");
    expect(screen.getByText(/Opening or reading a page is not recorded\./)).toBeVisible();
    expect(asked).toEqual(["people 0"]);
  });

  it("pages and starts again at the newest when the filter changes", async () => {
    respond([entry(1, {})], 51);
    withQuery(<ActivityTab />);
    expect(await screen.findByText("1 to 50 of 51")).toBeVisible();
    expect(screen.getByRole("button", { name: "Newer" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Older" }));
    expect(await screen.findByText("51 to 51 of 51")).toBeVisible();
    expect(screen.getByRole("button", { name: "Older" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Newer" }));
    await userEvent.click(await screen.findByRole("button", { name: "Older" }));
    await userEvent.selectOptions(screen.getByLabelText("Show"), "Exports");
    expect(await screen.findByText("1 to 50 of 51")).toBeVisible();
    expect(asked.at(-1)).toBe("export 0");
  });

  it("explains the passkey step, an empty record and an error", async () => {
    server.use(http.get(`${API}/audit-logs`, () => problem(401, "MFA_REQUIRED", "x")));
    const first = withQuery(<ActivityTab />);
    expect(await screen.findByText(/needs a passkey sign-in/)).toBeVisible();
    first.unmount();
    respond([]);
    const second = withQuery(<ActivityTab />);
    expect(await screen.findByText("Nothing recorded.")).toBeVisible();
    second.unmount();
    server.use(http.get(`${API}/audit-logs`, () => problem(500, "INTERNAL", "x")));
    withQuery(<ActivityTab />);
    expect(await screen.findByRole("button", { name: /try again|retry/i })).toBeVisible();
  });

  it("never hides an action it has no words for, and leaves out ids and empty values", () => {
    expect(activityAction("some.new")).toBe("some.new");
    expect(
      activityDetails({
        alert_id: "x",
        reason: null,
        filters: { epoch: null },
        changed: ["role", "active"],
      }),
    ).toBe("changed: role, active");
  });
});
