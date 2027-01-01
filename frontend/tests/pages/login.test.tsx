// req: FE-023, FE-032, UX-175, UX-229
import { screen, waitFor } from "@testing-library/react";
import LoginPage, { metadata } from "@/app/login/page";
import { nav, setLocation } from "@/tests/support/navigation";
import { renderSignedIn } from "@/tests/support/render";

describe("/login", () => {
  it("renders the brand-only header, the data bar and the form", async () => {
    setLocation("/login", "reason=expired&next=%2Fstudy");
    renderSignedIn(<LoginPage />, null);
    expect(await screen.findByRole("heading", { level: 1, name: "EchoWell" })).toBeVisible();
    expect(screen.getByTestId("data-bar")).toHaveTextContent(
      "No audio is stored or played anywhere in EchoWell.",
    );
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.getByText("Your session has ended. Please sign in again.")).toBeVisible();
  });

  it("says why after 15 minutes without use (SEC-039)", async () => {
    setLocation("/login", "reason=idle");
    renderSignedIn(<LoginPage />, null);
    expect(
      await screen.findByText(
        "You were signed out after 15 minutes without use. Please sign in again.",
      ),
    ).toBeVisible();
  });

  it("sets the page title through Next metadata, not an effect (FE-032, E2E-01)", () => {
    expect(metadata.title).toBe("Sign in – EchoWell");
  });

  it("sends a signed-in user on to next", async () => {
    setLocation("/login", "next=%2Fstudy");
    renderSignedIn(<LoginPage />, "researcher");
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/study"));
  });
});
