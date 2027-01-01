"use client";
// Login screen (TRD 11 §4.9; brand-only AppHeader + DataBar, FE-023). The page title comes from the
// metadata export in page.tsx (FE-032), not from an effect: on Next.js 16 the root layout's metadata
// could reset an effect-set title to "EchoWell" after a client redirect to /login (E2E-01).
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";
import { AppHeader } from "@/components/AppHeader/AppHeader";
import { DataBar } from "@/components/DataBar/DataBar";
import { LoginForm } from "@/components/LoginForm/LoginForm";
import { safeNext } from "@/lib/auth";
import { useAuth } from "@/lib/AuthProvider";

function LoginContent() {
  const params = useSearchParams();
  const router = useRouter();
  const { status } = useAuth();
  const next = params.get("next");
  const given = params.get("reason");
  const reason = given === "expired" || given === "idle" ? given : null;
  useEffect(() => {
    if (status === "signed-in") router.replace(safeNext(next));
  }, [status, next, router]);
  return <LoginForm next={next} reason={reason} />;
}

export function LoginScreen() {
  return (
    <>
      <AppHeader meta={undefined} active={null} variant="brand-only" />
      <DataBar meta={undefined} />
      <main id="main">
        <Suspense fallback={null}>
          <LoginContent />
        </Suspense>
      </main>
    </>
  );
}
