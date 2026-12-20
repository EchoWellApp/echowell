// req: TRD 12 SEC-201, SEC-202 (passkey step and recovery code; D-195)
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import meAdmin from "@/tests/fixtures/ds07/me-admin.json";
import { getToken } from "@/lib/auth";
import { API, fakeJwt, problem } from "@/tests/msw/handlers";
import { server } from "@/tests/msw/server";
import { nav } from "@/tests/support/navigation";
import { renderSignedIn } from "@/tests/support/render";
import { LoginForm } from "./LoginForm";

const startAuthentication = vi.fn();
vi.mock("@simplewebauthn/browser", () => ({
  startAuthentication: (...args: unknown[]) => startAuthentication(...args),
  startRegistration: vi.fn(),
}));

const token = (mfaRequired: boolean) =>
  HttpResponse.json({
    access_token: fakeJwt(),
    token_type: "bearer",
    expires_in: 3600,
    user: meAdmin,
    mfa_required: mfaRequired,
  });

async function signInWithPassword() {
  await userEvent.type(screen.getByLabelText("Email"), "admin@example.com");
  await userEvent.type(screen.getByLabelText("Password"), "secret");
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("Passkey step", () => {
  beforeEach(() => {
    startAuthentication.mockReset();
    vi.mocked(nav.router.replace).mockClear();
    server.use(
      http.post(`${API}/auth/login`, () => token(true)),
      http.post(`${API}/auth/passkeys/authentication-options`, () =>
        HttpResponse.json({ options: { challenge: "abc" }, challenge_token: "ct" }),
      ),
    );
  });

  it("asks for the passkey after the password and then signs in", async () => {
    startAuthentication.mockResolvedValue({ id: "cred" });
    let sent: unknown = null;
    server.use(
      http.post(`${API}/auth/passkeys/verify`, async ({ request }) => {
        sent = await request.json();
        return token(false);
      }),
    );
    renderSignedIn(<LoginForm next="/residents/R09" reason={null} />, null);
    await signInWithPassword();
    expect(await screen.findByRole("heading", { name: "Confirm it's you" })).toBeVisible();
    expect(nav.router.replace).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Use passkey" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/residents/R09"));
    expect(startAuthentication).toHaveBeenCalledWith({ optionsJSON: { challenge: "abc" } });
    expect(sent).toEqual({ credential: { id: "cred" }, challenge_token: "ct" });
    expect(getToken()).not.toBeNull();
  });

  it("keeps the user on the step when the passkey is refused", async () => {
    startAuthentication.mockResolvedValue({ id: "cred" });
    server.use(
      http.post(`${API}/auth/passkeys/verify`, () =>
        problem(401, "PASSKEY_INVALID", "Passkey not verified"),
      ),
    );
    renderSignedIn(<LoginForm next={null} reason={null} />, null);
    await signInWithPassword();
    await userEvent.click(await screen.findByRole("button", { name: "Use passkey" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The passkey was not accepted. Try again, or use a recovery code.",
    );
    expect(getToken()).not.toBeNull();
    expect(nav.router.replace).not.toHaveBeenCalled();
  });

  it("accepts a recovery code instead", async () => {
    server.use(
      http.post(`${API}/auth/recovery-codes/verify`, async ({ request }) => {
        const body = (await request.json()) as { code: string };
        return body.code === "abcde-12345"
          ? token(false)
          : problem(401, "PASSKEY_INVALID", "Passkey not verified");
      }),
    );
    renderSignedIn(<LoginForm next={null} reason={null} />, null);
    await signInWithPassword();
    await userEvent.click(
      await screen.findByRole("button", { name: "Use a recovery code instead" }),
    );
    await userEvent.type(screen.getByLabelText("Recovery code"), "wrong-00000");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That recovery code is not valid or was already used.",
    );
    await userEvent.clear(screen.getByLabelText("Recovery code"));
    await userEvent.type(screen.getByLabelText("Recovery code"), "abcde-12345");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/residents"));
  });

  it("goes back to the password form on Cancel", async () => {
    renderSignedIn(<LoginForm next={null} reason={null} />, null);
    await signInWithPassword();
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(await screen.findByLabelText("Password")).toHaveValue("");
  });
});
