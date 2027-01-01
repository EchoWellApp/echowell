// req: TRD 12 SEC-200 (add and remove passkeys, recovery codes shown once; D-195)
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import meAdmin from "@/tests/fixtures/ds07/me-admin.json";
import { API, fakeJwt, problem } from "@/tests/msw/handlers";
import { server } from "@/tests/msw/server";
import { renderSignedIn } from "@/tests/support/render";
import { PasskeySection } from "./PasskeySection";

const startRegistration = vi.fn();
vi.mock("@simplewebauthn/browser", () => ({
  startRegistration: (...args: unknown[]) => startRegistration(...args),
  startAuthentication: vi.fn(),
}));

const laptop = {
  id: "11111111-1111-1111-1111-111111111111",
  label: "Laptop",
  created_at: "2026-12-20T05:00:00Z",
  last_used_at: null,
};

describe("PasskeySection", () => {
  beforeEach(() => startRegistration.mockReset());

  it("adds the first passkey and shows the recovery codes once", async () => {
    let stored: (typeof laptop)[] = [];
    const passkeyToken = `${fakeJwt()}.passkey`;
    server.use(
      // As the API does: once protection is on, the password-only token is refused.
      http.get(`${API}/auth/passkeys`, ({ request }) =>
        stored.length && request.headers.get("Authorization") !== `Bearer ${passkeyToken}`
          ? problem(401, "MFA_REQUIRED", "Passkey sign-in required")
          : HttpResponse.json(stored),
      ),
      http.post(`${API}/auth/passkeys/registration-options`, () =>
        HttpResponse.json({ options: { challenge: "xyz" }, challenge_token: "ct" }),
      ),
      http.post(`${API}/auth/passkeys`, () => {
        stored = [laptop];
        return HttpResponse.json(
          {
            passkey: laptop,
            recovery_codes: ["abcde-12345", "fghij-67890"],
            session: {
              access_token: passkeyToken,
              token_type: "bearer",
              expires_in: 3600,
              user: meAdmin,
              mfa_required: false,
            },
          },
          { status: 201 },
        );
      }),
    );
    startRegistration.mockResolvedValue({ id: "cred" });
    renderSignedIn(<PasskeySection />, "admin");
    expect(
      await screen.findByText("No passkey yet. Sign-in uses your password only."),
    ).toBeVisible();
    await userEvent.type(screen.getByLabelText("Device name"), "Laptop");
    await userEvent.click(screen.getByRole("button", { name: "Add passkey" }));
    const codes = await screen.findByTestId("recovery-codes");
    expect(within(codes).getAllByRole("listitem")).toHaveLength(2);
    expect(startRegistration).toHaveBeenCalledWith({ optionsJSON: { challenge: "xyz" } });
    await userEvent.click(screen.getByRole("button", { name: "I saved them" }));
    expect(await screen.findByText("Sign-in protection is on.")).toBeVisible();
    expect(screen.queryByTestId("recovery-codes")).toBeNull();
  });

  it("says so when the passkey is not added", async () => {
    server.use(
      http.get(`${API}/auth/passkeys`, () => HttpResponse.json([])),
      http.post(`${API}/auth/passkeys/registration-options`, () =>
        HttpResponse.json({ options: {}, challenge_token: "ct" }),
      ),
      http.post(`${API}/auth/passkeys`, () =>
        problem(401, "PASSKEY_INVALID", "Passkey not verified"),
      ),
    );
    startRegistration.mockResolvedValue({ id: "cred" });
    renderSignedIn(<PasskeySection />, "admin");
    await userEvent.type(await screen.findByLabelText("Device name"), "Phone");
    await userEvent.click(screen.getByRole("button", { name: "Add passkey" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The passkey was not added. Try again.",
    );
  });

  it("removes a passkey after confirming", async () => {
    let removed = false;
    server.use(
      http.get(`${API}/auth/passkeys`, () => HttpResponse.json(removed ? [] : [laptop])),
      http.delete(`${API}/auth/passkeys/:id`, () => {
        removed = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    renderSignedIn(<PasskeySection />, "admin");
    await userEvent.click(await screen.findByRole("button", { name: "Remove Laptop" }));
    await waitFor(() => expect(removed).toBe(true));
    expect(
      await screen.findByText("No passkey yet. Sign-in uses your password only."),
    ).toBeVisible();
    confirm.mockRestore();
  });
});
