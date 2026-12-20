#!/usr/bin/env node
// Initial-JavaScript budget per dashboard route (TRD 03 NFR-012, TRD 13 TST-191, FEAT-079-FR-15).
//
// Run from frontend/ after `npm run build` (the `frontend` CI job runs it as `npm run check:bundle`):
//   node ../scripts/ci/check-bundle.mjs [--budget-kb 300] [--next-dir .next] [--port 3099]
//
// The dashboard pages are the App Router pages under the `(protected)` route group, read from the build's
// `.next/server/app-paths-manifest.json` (`/residents`, `/residents/[residentCode]` and its sections,
// `/admissions`, `/study`, `/admin`). The script starts the built app (`next start`), requests each page
// (the dynamic `[residentCode]` segment filled with a sample code) and takes the initial JavaScript from
// the page itself: every `<script src="/_next/static/….js">` in the HTML the browser receives. Each file is
// read from the build output, gzip-compressed (level 9) and summed per route. Scripts marked `nomodule`
// (the legacy polyfills, loaded only by browsers without ES-module support) are excluded, as in Next.js's
// own First Load JS figure. Fails (exit 1) when any route exceeds the budget (default 300 KB = 300 × 1024 B).
//
// Reading the served HTML replaces reading `.next/app-build-manifest.json`, which Next.js 16 no longer
// writes. The HTML lists every script the browser loads before the page is interactive, including the
// error and not-found boundaries of the layouts, so it counts at least what the manifest-based sum did.
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const args = process.argv.slice(2);
const option = (name, fallback) => {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
};
const budgetKb = Number(option("--budget-kb", "300"));
const nextDir = option("--next-dir", ".next");
const port = Number(option("--port", "3099"));
const DASHBOARD_GROUP = "/(protected)/";
const SAMPLE_PARAMS = { "[residentCode]": "R01" }; // matches RESIDENT_CODE_PATTERN
const START_TIMEOUT_MS = 60_000;

const appPathsFile = join(nextDir, "server", "app-paths-manifest.json");
if (!existsSync(appPathsFile)) {
  console.error(
    `check:bundle: ${appPathsFile} not found; run \`npm run build\` first.`,
  );
  process.exit(2);
}
const pages = Object.keys(JSON.parse(readFileSync(appPathsFile, "utf8")))
  .filter((e) => e.startsWith(DASHBOARD_GROUP) && e.endsWith("/page"))
  .sort();
if (pages.length === 0) {
  console.error(
    "check:bundle: no dashboard pages found in app-paths-manifest.json",
  );
  process.exit(2);
}

// "/(protected)/residents/[residentCode]/trends/page" -> "/residents/[residentCode]/trends"
const routeOf = (entry) =>
  entry.replace("/(protected)", "").replace(/\/page$/, "") || "/";
const urlPathOf = (route) =>
  route
    .split("/")
    .map((part) => SAMPLE_PARAMS[part] ?? part)
    .join("/");

const SCRIPT_TAG = /<script\b[^>]*>/gi;
const SRC = /\bsrc=["']([^"']+)["']/i;
const NOMODULE = /\bnomodule\b/i;
const scriptsOf = (html) => {
  const files = new Set();
  for (const [tag] of html.matchAll(SCRIPT_TAG)) {
    const src = tag.match(SRC)?.[1];
    if (!src || NOMODULE.test(tag)) continue;
    const path = src.split("?")[0];
    if (path.startsWith("/_next/static/") && path.endsWith(".js"))
      files.add(decodeURIComponent(path.slice("/_next/".length)));
  }
  return files;
};

const sizes = new Map();
const gzipSize = (file) => {
  if (!sizes.has(file)) {
    const onDisk = join(nextDir, file);
    if (!existsSync(onDisk))
      throw new Error(`script ${file} is not in ${nextDir}`);
    sizes.set(file, gzipSync(readFileSync(onDisk), { level: 9 }).length);
  }
  return sizes.get(file);
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const base = `http://127.0.0.1:${port}`;
const server = spawn(
  "node_modules/.bin/next",
  ["start", "-p", String(port), "-H", "127.0.0.1"],
  {
    stdio: ["ignore", "ignore", "inherit"],
    env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" },
  },
);
let serverExited = false;
server.on("exit", () => {
  serverExited = true;
});

const waitForServer = async () => {
  const deadline = Date.now() + START_TIMEOUT_MS;
  while (Date.now() < deadline) {
    if (serverExited) throw new Error("next start exited before serving");
    try {
      const response = await fetch(`${base}/login`);
      if (response.ok) return;
    } catch {
      // not listening yet
    }
    await sleep(500);
  }
  throw new Error(
    `next start did not serve ${base}/login within ${START_TIMEOUT_MS / 1000} s`,
  );
};

let exitCode = 0;
try {
  await waitForServer();
  const budget = budgetKb * 1024;
  const rows = [];
  for (const entry of pages) {
    const route = routeOf(entry);
    const response = await fetch(`${base}${urlPathOf(route)}`);
    if (!response.ok) throw new Error(`${route}: HTTP ${response.status}`);
    const files = scriptsOf(await response.text());
    if (files.size === 0)
      throw new Error(`${route}: no /_next/static scripts in the page`);
    const bytes = [...files].reduce((sum, file) => sum + gzipSize(file), 0);
    rows.push({
      route,
      kb: bytes / 1024,
      count: files.size,
      ok: bytes <= budget,
    });
  }

  console.log(
    `Initial JavaScript per dashboard route (gzip), budget ${budgetKb} KB (NFR-012, TST-191)`,
  );
  for (const { route, kb, count, ok } of rows) {
    console.log(
      `${ok ? "ok  " : "FAIL"}  ${kb.toFixed(1).padStart(7)} KB  ${String(count).padStart(2)} scripts  ${route}`,
    );
  }
  const failed = rows.filter((r) => !r.ok);
  if (failed.length > 0) {
    console.error(
      `check:bundle: ${failed.length} route(s) exceed ${budgetKb} KB of initial JavaScript (gzip).`,
    );
    exitCode = 1;
  }
} catch (error) {
  console.error(`check:bundle: ${error.message}`);
  exitCode = 2;
} finally {
  server.kill("SIGTERM");
}
process.exit(exitCode);
