// req: TRD 12 SEC-039 (sign out after 15 minutes without use)
import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import ProtectedLayout from "@/app/(protected)/layout";
import { getToken } from "@/lib/auth";
import { useAuth } from "@/lib/AuthProvider";
import { IDLE_LIMIT_MS } from "@/lib/useIdleTimer";
import { API } from "@/tests/msw/handlers";
import { server } from "@/tests/msw/server";
import { nav } from "@/tests/support/navigation";
import { renderSignedIn } from "@/tests/support/render";

const MINUTE = 60_000;
const idleUrl = (path: string) => `/login?reason=idle&next=${encodeURIComponent(path)}`;

function Who() {
  return <p>{useAuth().status}</p>;
}

describe("sign out after 15 minutes without use", () => {
  let logoutToken: string | null;

  beforeEach(async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    nav.router.replace.mockClear();
    logoutToken = null;
    window.history.pushState({}, "", "/residents/R09");
    server.use(
      http.post(`${API}/auth/logout`, ({ request }) => {
        logoutToken = request.headers.get("Authorization");
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderSignedIn(<Who />, "clinician");
    await screen.findByText("signed-in");
  });
  afterEach(() => vi.useRealTimers());

  const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

  it("signs out, clears the token and records the logout", async () => {
    expect(IDLE_LIMIT_MS).toBe(15 * MINUTE);
    const token = getToken();
    await wait(14 * MINUTE);
    expect(screen.getByText("signed-in")).toBeVisible();
    await wait(1.5 * MINUTE);
    expect(screen.getByText("signed-out")).toBeVisible();
    expect(getToken()).toBeNull();
    expect(nav.router.replace).toHaveBeenCalledWith(idleUrl("/residents/R09"));
    expect(logoutToken).toBe(`Bearer ${token}`);
  });

  it.each(["pointerMove", "keyDown", "wheel", "touchStart"] as const)(
    "starts the 15 minutes again on %s",
    async (event) => {
      await wait(14 * MINUTE);
      fireEvent[event](document.body);
      await wait(14 * MINUTE);
      expect(screen.getByText("signed-in")).toBeVisible();
      await wait(1.5 * MINUTE);
      expect(screen.getByText("signed-out")).toBeVisible();
    },
  );

  it("signs out on the first touch after the computer was asleep", async () => {
    vi.setSystemTime(Date.now() + 40 * MINUTE); // timers do not run while asleep
    await act(async () => void fireEvent.keyDown(document.body));
    expect(screen.getByText("signed-out")).toBeVisible();
  });

  it("keeps the reason in the address when the page is protected", async () => {
    cleanup();
    renderSignedIn(
      <ProtectedLayout>
        <p>content</p>
      </ProtectedLayout>,
      "clinician",
    );
    await screen.findByText("content");
    nav.router.replace.mockClear();
    await wait(15.5 * MINUTE);
    expect(nav.router.replace.mock.calls).toEqual([[idleUrl("/residents/R09")]]);
  });

  it("does nothing more once signed out", async () => {
    await wait(16 * MINUTE);
    nav.router.replace.mockClear();
    await wait(60 * MINUTE);
    expect(nav.router.replace).not.toHaveBeenCalled();
  });
});
