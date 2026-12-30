import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

function findSystemChrome(): boolean {
  if (process.env.CI) {
    return false;
  }
  if (process.platform === "darwin") {
    return fs.existsSync(
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    );
  }
  if (process.platform === "win32") {
    const roots = [
      process.env.PROGRAMFILES,
      process.env["PROGRAMFILES(X86)"],
      process.env.LOCALAPPDATA,
    ].filter((dir): dir is string => Boolean(dir && dir.trim()));
    return roots.some((root) =>
      fs.existsSync(
        path.join(root, "Google", "Chrome", "Application", "chrome.exe"),
      ),
    );
  }
  return fs.existsSync("/opt/google/chrome/chrome");
}

const hasSystemChrome = findSystemChrome();

const distIndexPath = fileURLToPath(
  new URL("./dist/index.html", import.meta.url),
);
const usePrebuiltDist = Boolean(
  process.env.CI && fs.existsSync(distIndexPath),
);

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.pw.ts",
  fullyParallel: true,
  timeout: process.env.CI ? 60_000 : 30_000,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : undefined,
  use: {
    baseURL: "http://127.0.0.1:4173",
    channel: hasSystemChrome ? "chrome" : undefined,
    locale: "zh-CN",
    viewport: { width: 1280, height: 850 },
    trace: process.env.CI ? "on-first-retry" : "off",
    screenshot: process.env.CI ? "only-on-failure" : "off",
  },
  webServer: {
    command: usePrebuiltDist
      ? "npm run preview -- --port 4173 --strictPort"
      : "npm run preview:e2e",
    url: "http://127.0.0.1:4173",
    reuseExistingServer: !process.env.CI,
  },
  reporter: "list",
});
