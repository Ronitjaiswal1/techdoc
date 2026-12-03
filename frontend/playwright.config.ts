import { defineConfig, devices } from "@playwright/test";
import { rmSync } from "node:fs";
import path from "node:path";

/**
 * Real-browser e2e (Gate G3). Starts two real processes and stops them afterwards:
 *  - the FastAPI backend (uvicorn) with providers "local,batch": on this laptop local inference is
 *    unavailable, so known sample pages are served by the BatchArtifactProvider from the verified
 *    reconstruction run v2, clearly labelled as not live; unknown pages fail with no_live_provider.
 *  - the production Next.js build (`npm run build` first) on port 3100, proxying /api to the backend.
 * Uses the installed, signed Google Chrome (channel "chrome") rather than a downloaded browser.
 */
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "var", "e2e");
const API_PORT = 8000; // must match TECHDOC_API_URL baked into the build (default http://127.0.0.1:8000)
const WEB_PORT = 3100;

if (!process.env.TEST_WORKER_INDEX) rmSync(DATA, { recursive: true, force: true });

export default defineConfig({
  testDir: "./e2e",
  outputDir: "./e2e-results",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["json", { outputFile: "e2e-results/report.json" }]],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    channel: "chrome",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel: "chrome", viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 7"], channel: "chrome" } },
  ],
  webServer: [
    {
      command: `python -m uvicorn techdoc_api.app:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: ROOT,
      url: `http://127.0.0.1:${API_PORT}/health`,
      reuseExistingServer: false,
      timeout: 60_000,
      stdout: "ignore",
      stderr: "pipe",
      env: {
        PYTHONPATH: path.join(ROOT, "src"),
        TECHDOC_DATA_DIR: DATA,
        TECHDOC_PROVIDERS: "local,batch",
        TECHDOC_BATCH_RUN_DIR: path.join(ROOT, "runs", "reconstruction", "v2", "output"),
        TECHDOC_BATCH_LABEL: "techdoc-03-mvp-reconstruction v2 (Kaggle CPU)",
        TECHDOC_BATCH_INPUT_DIRS: [path.join(ROOT, "samples", "real"), path.join(ROOT, "samples", "synthetic")].join(path.delimiter),
        TECHDOC_RATE_PER_MIN: "300",
      },
    },
    {
      command: `npx next start -p ${WEB_PORT} -H 127.0.0.1`,
      cwd: __dirname,
      url: `http://127.0.0.1:${WEB_PORT}/`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { NEXT_TELEMETRY_DISABLED: "1" },
    },
  ],
});
