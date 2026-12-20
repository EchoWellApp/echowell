// req: TRD 12 SEC-203 (in-app deletion for an admin with a passkey sign-in; D-195, IRB D7)
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { getToken } from "@/lib/auth";
import { API, problem } from "@/tests/msw/handlers";
import { server } from "@/tests/msw/server";
import { renderSignedIn } from "@/tests/support/render";
import { ParticipantDataSection } from "./ParticipantDataSection";

const flagged = [
  {
    raw_session_id: "a1",
    resident_code: "H01A",
    device_code: "D01",
    timestamp_utc: "2027-02-01T15:00:00Z",
    speaker_check: "other",
    speaker_score: 0.2,
  },
  {
    raw_session_id: "a2",
    resident_code: "H02A",
    device_code: "D02",
    timestamp_utc: "2027-02-02T15:00:00Z",
    speaker_check: "uncertain",
    speaker_score: null,
  },
];

describe("ParticipantDataSection", () => {
  it("withdraws and deletes after the code is typed twice", async () => {
    let sent: unknown = null;
    server.use(
      http.post(`${API}/residents/:code/delete-data`, async ({ request, params }) => {
        sent = { code: params.code, ...((await request.json()) as object) };
        return HttpResponse.json({
          resident_code: "H03A",
          withdrawn_on: "2027-02-10",
          row_counts: { raw_sessions: 12, scores: 3 },
        });
      }),
    );
    renderSignedIn(<ParticipantDataSection />, "admin");
    const button = screen.getByRole("button", { name: "Withdraw and delete data" });
    await userEvent.type(screen.getByLabelText("Participant code"), "H03A");
    expect(button).toBeDisabled();
    await userEvent.type(
      screen.getByLabelText("Type the participant code again to confirm"),
      "H03A",
    );
    await userEvent.click(button);
    expect(
      await screen.findByText(
        "Deleted 15 records for H03A. H03A stays listed as withdrawn from study.",
      ),
    ).toBeVisible();
    expect(sent).toEqual({ code: "H03A", confirm_resident_code: "H03A", withdrawn_on: null });
  });

  it("explains the passkey requirement without signing the admin out", async () => {
    server.use(
      http.post(`${API}/residents/:code/delete-data`, () =>
        problem(401, "MFA_REQUIRED", "Passkey sign-in required"),
      ),
      http.get(`${API}/non-user-checkins`, () =>
        problem(401, "MFA_REQUIRED", "Passkey sign-in required"),
      ),
    );
    renderSignedIn(<ParticipantDataSection />, "admin");
    await userEvent.type(screen.getByLabelText("Participant code"), "H03A");
    await userEvent.type(
      screen.getByLabelText("Type the participant code again to confirm"),
      "H03A",
    );
    await userEvent.click(screen.getByRole("button", { name: "Withdraw and delete data" }));
    expect(await screen.findAllByText(/These actions need a passkey sign-in/)).toHaveLength(2);
    expect(getToken()).not.toBeNull();
  });

  it("says when the dataset is locked", async () => {
    server.use(
      http.post(`${API}/residents/:code/delete-data`, () =>
        problem(409, "DELETION_NOT_ALLOWED", "Deletion not allowed"),
      ),
    );
    renderSignedIn(<ParticipantDataSection />, "admin");
    await userEvent.type(screen.getByLabelText("Participant code"), "H03A");
    await userEvent.type(
      screen.getByLabelText("Type the participant code again to confirm"),
      "H03A",
    );
    await userEvent.click(screen.getByRole("button", { name: "Withdraw and delete data" }));
    expect(
      await screen.findByText(
        "Not deleted: the dataset is locked or this participant was already deleted.",
      ),
    ).toBeVisible();
  });

  it("lists flagged check-ins and deletes the selected ones after DELETE is typed", async () => {
    let items = flagged;
    let sent: unknown = null;
    server.use(
      http.get(`${API}/non-user-checkins`, () => HttpResponse.json({ items })),
      http.post(`${API}/non-user-checkins/delete`, async ({ request }) => {
        sent = await request.json();
        items = [];
        return HttpResponse.json({ deleted: 2 });
      }),
    );
    renderSignedIn(<ParticipantDataSection />, "admin");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Select all" }));
    const button = screen.getByRole("button", { name: "Delete selected" });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "DELETE");
    await userEvent.click(button);
    expect(await screen.findByText("Deleted 2 check-ins.")).toBeVisible();
    expect(sent).toEqual({ raw_session_ids: ["a1", "a2"], confirm: "DELETE" });
    await waitFor(() => expect(screen.getByText("Nothing flagged.")).toBeVisible());
  });

  it("selects single rows", async () => {
    server.use(http.get(`${API}/non-user-checkins`, () => HttpResponse.json({ items: flagged })));
    renderSignedIn(<ParticipantDataSection />, "admin");
    const row = await screen.findByRole("checkbox", { name: "H01A 2027-02-01T15:00:00Z" });
    await userEvent.click(row);
    expect(row).toBeChecked();
    await userEvent.click(row);
    expect(row).not.toBeChecked();
  });
});
