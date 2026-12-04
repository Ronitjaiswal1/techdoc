// Upload one page through the real web UI (installed Chrome) and print the task id.
//   node automation/ui/upload_page.mjs <image> [baseURL]
// Used to queue the held-out page for the batch-inference run (G4 evidence).
import { createRequire } from "node:module";
import path from "node:path";
const require = createRequire(path.resolve("frontend/package.json"));
const { chromium } = require("@playwright/test");

const [image, base = "http://127.0.0.1:3000"] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage();
await page.goto(`${base}/upload`);
await page.getByTestId("file-input").setInputFiles(image);
await page.getByTestId("start-translation").click();
await page.waitForURL(/\/tasks\/[0-9a-f]{32}$/);
const id = page.url().split("/").pop();
await page.waitForTimeout(3000);
await page.screenshot({ path: `var/upload-${id}.png`, fullPage: true });
console.log(JSON.stringify({ task_id: id, url: page.url(), state: await page.getByTestId("task-state").textContent() }));
await browser.close();
