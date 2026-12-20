// `Cache-Control: private, no-store` on protected pages (TRD 04 FE-042); no CSP here (FE-060).
// Next.js 16 renamed middleware.ts to proxy.ts; the behaviour is unchanged.
import { NextResponse } from "next/server";

export function proxy() {
  const response = NextResponse.next();
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

export const config = {
  matcher: ["/residents/:path*", "/admissions/:path*", "/study/:path*", "/admin/:path*", "/login"],
};
