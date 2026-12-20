// /login route (TRD 11 §4.9). A server file so the page title is set through Next metadata
// ("Sign in – EchoWell", FE-032, UX-229), which Next keeps in step on client navigation.
import type { Metadata } from "next";
import { pageTitle } from "@/lib/wording/common";
import { LoginScreen } from "./LoginScreen";

export const metadata: Metadata = {
  title: pageTitle("Sign in"),
};

export default function LoginPage() {
  return <LoginScreen />;
}
