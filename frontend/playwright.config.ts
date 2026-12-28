import { defineConfig, devices } from "@playwright/test";
import { rmSync } from "node:fs";
import path from "node:path";

/**
 * Real-browser e2e (Gates G3/G4). Starts real processes and stops them afterwards:
 *  - the FastAPI backend (uvicorn) with providers "local,batch" and the batch queue on: on this laptop
 *    local inference is unavailable, so known sample pages are served as labelled *demo* results from
 *    the verified reconstruction run v2, and any other page is queued for *batch* inference;
 *  - the production Next.js build (`npm run build` first) on port 3100, whose runtime proxy targets
 *    the backend through TECHDOC_API_URL;
 *  - a second instance on 3101 whose TECHDOC_API_URL points at a closed port (backend-unavailable test).
 * Uses the installed, signed Google Chrome (channel "chrome") rather than a downloaded browser.
 */
/** Python with requirements/test.txt installed (TECHDOC_PYTHON, e.g. var/venv-api/Scripts/python); default "python". */
const py = process.env.TECHDOC_PYTHON;
export const PYTHON = py ? (/[\\/]/.test(py) ? path.resolve(py) : py) : "python"; // a path is resolved from the current directory
const ROOT = path.resolve(__dirname, "..");
const DATA = path.join(ROOT, "var", "e2e");
const API_PORT = 8810;
const WEB_PORT = 3100;
const DEAD_WEB_PORT = 3101; // frontend whose backend is unreachable
const DEAD_API_PORT = 8811; // nothing listens here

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
      command: `${PYTHON} -m uvicorn techdoc_api.app:app --host 127.0.0.1 --port ${API_PORT}`,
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
        // CI has no runs/ (git-ignored): it copies the committed recorded results (pages-demo/recorded, the
        // same v2 run's files) into <dir>/mvp/ and points TECHDOC_E2E_BATCH_RUN_DIR there.
        TECHDOC_BATCH_RUN_DIR: process.env.TECHDOC_E2E_BATCH_RUN_DIR
          ? path.resolve(process.env.TECHDOC_E2E_BATCH_RUN_DIR)
          : path.join(ROOT, "runs", "reconstruction", "v2", "output"),
        TECHDOC_BATCH_LABEL: "techdoc-03-mvp-reconstruction v2 (Kaggle CPU)",
        TECHDOC_BATCH_INPUT_DIRS: [path.join(ROOT, "samples", "real"), path.join(ROOT, "samples", "synthetic")].join(path.delimiter),
        TECHDOC_RATE_PER_MIN: "300",
        TECHDOC_BATCH_QUEUE: "1",
      },
    },
    {
      command: `npx next start -p ${WEB_PORT} -H 127.0.0.1`,
      cwd: __dirname,
      url: `http://127.0.0.1:${WEB_PORT}/`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { NEXT_TELEMETRY_DISABLED: "1", TECHDOC_API_URL: `http://127.0.0.1:${API_PORT}` },
    },
    {
      command: `npx next start -p ${DEAD_WEB_PORT} -H 127.0.0.1`,
      cwd: __dirname,
      url: `http://127.0.0.1:${DEAD_WEB_PORT}/`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { NEXT_TELEMETRY_DISABLED: "1", TECHDOC_API_URL: `http://127.0.0.1:${DEAD_API_PORT}` },
    },
  ],
});
