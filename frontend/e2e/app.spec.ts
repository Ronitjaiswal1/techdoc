import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { AxeBuilder } from "@axe-core/playwright";
import { rmSync } from "node:fs";
import path from "node:path";
import { batchImport, batchKey, brokenRunOutput, DATA, DEAD_BASE, HOLDOUT, latestBatchRun } from "./backend";
import { expectImagesLoaded, expectNoHorizontalScroll, freshPng, shot } from "./helpers";

type ApiBlock = { block_id: string; type: "text" | "equation" | "graph"; order: number; source_text?: string; bbox: number[] };
type ApiResult = { document: { status: string; blocks: ApiBlock[] }; provenance: { live: boolean; provider: string } };

const SAMPLE = "syn_math_calculus.png"; // verified v2 batch result: completed, 5 text, 3 equations, 1 figure
const DEVANAGARI = /[ऀ-ॿ]{3,}/;

// One serial flow per project; later steps reuse the document created by the upload step.
test.describe.configure({ mode: "serial" });

let taskId = "";
let result: ApiResult;
let failedId = "";
// localStorage entries written by the upload page itself (each test has a fresh browser context)
const recentWritten: unknown[] = [];
const RECENT_KEY = "techdoc.recent.v1";
const takeRecent = async (p: Page) =>
  recentWritten.push(...(JSON.parse((await p.evaluate((k) => localStorage.getItem(k), RECENT_KEY)) ?? "[]") as unknown[]));

const isMobile = (p: Page) => (p.viewportSize()?.width ?? 1440) < 1024;

test("landing page renders honestly", async ({ page }, info) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  // the real specimen from the verified run renders KaTeX
  await expect(page.locator(".katex").first()).toBeVisible();
  await expect(page.locator("[data-math-error]")).toHaveCount(0);
  await expect(page.locator("body")).toContainText(DEVANAGARI);
  await expectNoHorizontalScroll(page);
  await shot(page, info, "1-landing");
});

test("upload rejects a non-image client-side and a fake PNG server-side", async ({ page }, info) => {
  await page.goto("/upload");
  await expect(page.getByTestId("server-mode")).toContainText("Batch mode");
  await page.getByTestId("file-input").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.getByTestId("upload-error")).toContainText("is not a PDF or a PNG, JPEG or WEBP image");
  await shot(page, info, "2-upload-invalid");

  // passes the browser pre-check (type + size) but the server sniffs the bytes and refuses it
  await page.getByTestId("file-input").setInputFiles({ name: "fake.png", mimeType: "image/png", buffer: Buffer.from("not really a png") });
  await expect(page.getByTestId("file-name")).toHaveText("fake.png");
  await page.getByTestId("start-translation").click();
  await expect(page.getByTestId("upload-error")).toBeVisible();
  await expect(page).toHaveURL(/\/upload$/);
});

test("sample page: upload → processing → workspace (demo result, labelled as such)", async ({ page }, info) => {
  await page.goto("/upload");
  await page.getByTestId(`sample-${SAMPLE}`).click();
  await expect(page.getByTestId("file-name")).toHaveText(SAMPLE);
  await expectImagesLoaded(page, 'section[aria-label="Selected page"] img');
  await expectNoHorizontalScroll(page);
  await shot(page, info, "2-upload-preview");

  await page.getByTestId("start-translation").click();
  await page.waitForURL(/\/tasks\/[^/]+$/);
  // the processing screen redirects to the workspace as soon as a result exists
  await page.waitForURL(/\/documents\/[^/]+$/, { timeout: 45_000 });
  taskId = page.url().split("/").pop()!;
  await takeRecent(page);

  const res = await page.request.get(`/api/v1/results/${taskId}`);
  expect(res.ok()).toBeTruthy();
  result = (await res.json()) as ApiResult;
  expect(result.provenance.live).toBe(false);
  expect(result.document.status).toBe("completed");

  await expect(page.getByTestId("provenance").first()).toHaveAttribute("data-mode", "demo");
  await expect(page.getByTestId("provenance").first()).toContainText("Demo result — not processed for this upload");
  await expect(page.getByTestId("doc-status")).toHaveText("Complete");

  const viewer = page.getByTestId("translated-viewer");
  await expect(viewer).toContainText(DEVANAGARI);
  const eqCount = result.document.blocks.filter((b) => b.type === "equation").length;
  expect(await viewer.locator(".katex-display").count()).toBeGreaterThanOrEqual(eqCount);
  await expect(viewer.locator("[data-math-error]")).toHaveCount(0);
  await expect(viewer.locator("img").first()).toBeVisible(); // figure crop
  await expectImagesLoaded(page, '[data-testid="translated-viewer"] img');

  // Devanagari is set in Noto Sans Devanagari (self-hosted via next/font)
  const fam = await viewer.locator(".hindi").first().evaluate((el) => getComputedStyle(el).fontFamily);
  expect(fam).toMatch(/Noto.Sans.Devanagari/i);
  await page.evaluate(() => document.fonts.ready);
  const loaded = await page.evaluate(() =>
    [...document.fonts].filter((f) => /Noto.Sans.Devanagari/i.test(f.family) && f.status === "loaded").length,
  );
  expect(loaded, "a Noto Sans Devanagari face is actually loaded").toBeGreaterThan(0);

  await expectNoHorizontalScroll(page);
  await shot(page, info, "4-workspace");
});

test("bounding boxes map both ways between the original and the Hindi text", async ({ page }, info) => {
  await page.goto(`/documents/${taskId}`);
  const eq = result.document.blocks.find((b) => b.type === "equation")!;
  const txt = [...result.document.blocks].filter((b) => b.type === "text").sort((a, b) => b.order - a.order)[0]!;

  if (isMobile(page)) {
    await expect(page.getByTestId("original-viewer")).toBeHidden();
    await page.getByRole("button", { name: "Original", exact: true }).click();
  }
  await expect(page.getByTestId("original-viewer")).toBeVisible();
  await expectImagesLoaded(page, '[data-testid="original-viewer"] img');

  // original → Hindi
  await page.locator(`[data-region="${eq.block_id}"]`).click();
  const eqBlock = page.locator(`[data-block="${eq.block_id}"]`);
  await expect(eqBlock).toHaveAttribute("data-selected", "true");
  await expect(eqBlock).toBeInViewport();
  await expect(page.locator(`[data-region="${eq.block_id}"]`)).toHaveAttribute("aria-pressed", "true");
  await expect(eqBlock.locator("pre")).toBeVisible(); // raw LaTeX shown for the selected equation
  await shot(page, info, "4-workspace-selected");

  // Hindi → original (explicit locate button; keyboard-reachable)
  const txtBlock = page.locator(`[data-block="${txt.block_id}"]`);
  await txtBlock.scrollIntoViewIfNeeded();
  await txtBlock.locator("[data-locate]").click();
  await expect(txtBlock).toHaveAttribute("data-selected", "true");
  await expect(page.locator(`[data-region="${txt.block_id}"]`)).toHaveAttribute("aria-pressed", "true");
  if (isMobile(page)) {
    await page.getByRole("button", { name: "Original", exact: true }).click();
  }
  await expect(page.locator(`[data-region="${txt.block_id}"]`)).toBeInViewport();

  // keyboard on a region
  await page.locator(`[data-region="${eq.block_id}"]`).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(`[data-region="${eq.block_id}"]`)).toHaveAttribute("aria-pressed", "true");

  // zoom and overlay toggle
  if (isMobile(page)) await page.getByRole("button", { name: "Original", exact: true }).click();
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(page.getByTestId("zoom-level")).toHaveText("125%");
  await page.getByTestId("toggle-overlay").click();
  await expect(page.locator("[data-region]")).toHaveCount(1); // only the selected region stays outlined
  await page.getByTestId("toggle-overlay").click();
  await expect(page.locator("[data-region]")).toHaveCount(result.document.blocks.length);
});

test("bilingual mode shows the English source next to the Hindi", async ({ page }) => {
  await page.goto(`/documents/${taskId}`);
  const src = result.document.blocks.find((b) => b.type === "text" && (b.source_text ?? "").length > 20)!;
  const snippet = src.source_text!.split(/\s+/).slice(0, 3).join(" ");
  const viewer = page.getByTestId("translated-viewer");
  await expect(viewer).not.toContainText(snippet);
  await page.getByTestId("mode-bilingual").click();
  await expect(viewer).toContainText(snippet);
  await page.getByTestId("mode-hindi").click();
  await expect(viewer).not.toContainText(snippet);
});

test("page mode: the original beside the Hindi page; a correction previews live, saves and reverts", async ({ page }, info) => {
  await page.goto(`/documents/${taskId}`);
  await page.getByTestId("mode-layout").click();
  const hindi = page.getByTestId("compare-hindi");
  await expect(hindi).toBeVisible();
  if (!isMobile(page)) await expect(page.getByTestId("compare-original")).toBeVisible();
  await expectImagesLoaded(page, "[data-testid^=compare-] img");
  await expectNoHorizontalScroll(page);

  const block = hindi.locator("[data-fit-box]").first();
  const blockId = await block.getAttribute("data-block");
  await block.click();
  const fix = "सुधारा गया अनुवाद";
  await page.getByTestId("block-editor-text").fill(fix);
  await expect(hindi).toContainText(fix); // live preview before saving
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
  await shot(page, info, "page-mode-editing");
  await page.getByTestId("block-editor-save").click();
  await expect(page.getByTestId("block-editor")).toHaveCount(0);
  await expect(page.getByTestId("edited-count")).toContainText("1 block corrected");
  await expect(hindi).toContainText(fix);

  const saved = (await (await page.request.get(`/api/v1/results/${taskId}`)).json()) as { edits: Record<string, { text: string }> };
  expect(saved.edits[blockId!]?.text).toBe(fix);

  await hindi.locator(`[data-block="${blockId}"]`).click();
  await page.getByTestId("block-editor-revert").click();
  await expect(page.getByTestId("edited-count")).toHaveCount(0);
  await expect(hindi).not.toContainText(fix);
  const reverted = (await (await page.request.get(`/api/v1/results/${taskId}`)).json()) as { edits: Record<string, unknown> };
  expect(reverted.edits).toEqual({});
});

test("export dialog downloads JSON, Markdown, HTML and ZIP", async ({ page }, info) => {
  await page.goto(`/documents/${taskId}`);
  await page.getByTestId("open-export").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await shot(page, info, "6-export-dialog");

  const grab = async (f: string) => {
    const [d] = await Promise.all([page.waitForEvent("download"), page.getByTestId(`download-${f}`).click()]);
    expect(d.suggestedFilename()).toBe(`techdoc-${taskId}.${f}`);
    return readFileSync((await d.path())!);
  };
  const json = JSON.parse((await grab("json")).toString("utf8"));
  expect(json.blocks.length).toBe(result.document.blocks.length);
  const md = (await grab("md")).toString("utf8");
  expect(md).toMatch(DEVANAGARI);
  expect(md).toContain("$$");
  const html = (await grab("html")).toString("utf8");
  expect(html).toContain("katex@0.19.1");
  expect(html).toMatch(/integrity="sha384-/);
  const zip = await grab("zip");
  expect(zip.subarray(0, 2).toString("latin1")).toBe("PK");
  expect(zip.includes(Buffer.from("provenance.json"))).toBe(true);
});

test("quality review lists warnings, formulas with crops, metrics and models", async ({ page }, info) => {
  await page.goto(`/documents/${taskId}`);
  await page.getByRole("link", { name: /Review/ }).click();
  await page.waitForURL(/\/review$/);
  await expect(page.getByRole("heading", { name: "Quality review" })).toBeVisible();
  const eqCount = result.document.blocks.filter((b) => b.type === "equation").length;
  await expect(page.getByTestId("formula-row")).toHaveCount(eqCount);
  await expect(page.locator("[data-testid=formula-row] [data-math-error]")).toHaveCount(0);
  await expectImagesLoaded(page, "[data-testid=formula-row] img");
  await expect(page.getByText("Demo result (batch_artifact)")).toBeVisible();
  await expect(page.getByText(/not a human verification/)).toBeVisible();
  await expectNoHorizontalScroll(page);
  await shot(page, info, "5-review");
});

test("export page offers the four formats and no PDF", async ({ page }, info) => {
  await page.goto(`/documents/${taskId}/export`);
  for (const f of ["zip", "html", "md", "json"]) await expect(page.getByTestId(`download-${f}`)).toBeVisible();
  await expect(page.getByText(/PDF export for single pages is not offered/)).toBeVisible();
  await expectNoHorizontalScroll(page);
  await shot(page, info, "6-export");
});

test("a partial result surfaces every warning in the workspace and the review", async ({ page }, info) => {
  await page.goto("/upload");
  await page.getByTestId("sample-syn_physics_newton.png").click();
  await page.getByTestId("start-translation").click();
  await page.waitForURL(/\/documents\/[^/]+$/, { timeout: 45_000 });
  const id = page.url().split("/").pop()!;
  const r = (await (await page.request.get(`/api/v1/results/${id}`)).json()) as {
    document: { status: string; warnings?: string[]; blocks: { warnings?: string[] }[] };
  };
  expect(r.document.status).toBe("partial");
  const blockWarnings = r.document.blocks.reduce((n, b) => n + (b.warnings ?? []).length, 0);
  const total = blockWarnings + (r.document.warnings ?? []).length;
  expect(total).toBeGreaterThan(0);
  await expect(page.getByTestId("doc-status")).toHaveText("Partial — review warnings");
  await expect(page.locator("[data-testid=translated-viewer] [data-warning]")).toHaveCount(blockWarnings);

  await page.getByRole("link", { name: `Review (${total})` }).click();
  await page.waitForURL(/\/review$/);
  await expect(page.locator("main [data-warning]")).toHaveCount(total);
  await expect(page.getByText(/No text block was flagged|Block \d+ · English source/).first()).toBeVisible();
  await shot(page, info, "5-review-partial");

  if (!isMobile(page)) {
    await page.goto(`/documents/${id}`);
    const toggle = page.getByRole("button", { name: /Switch to dark theme/ });
    await toggle.click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.locator("[data-testid=translated-viewer] .katex").first()).toBeVisible();
    await shot(page, info, "4-workspace-dark");
  }
});

test("an unknown page is queued for batch inference, survives a refresh and can be cancelled", async ({ page }, info) => {
  await page.goto("/upload");
  await page.getByTestId("file-input").setInputFiles({ name: "fresh-page.png", mimeType: "image/png", buffer: freshPng() });
  await page.getByTestId("start-translation").click();
  await page.waitForURL(/\/tasks\/[^/]+$/);
  failedId = page.url().split("/").pop()!;
  await takeRecent(page);
  await expect(page.getByTestId("task-state")).toHaveText("Waiting for batch run", { timeout: 30_000 });
  await expect(page.getByTestId("batch-wait")).toContainText("only the page image is sent");
  await expect(page.locator('[data-stage="batch_wait"]')).toHaveAttribute("data-state", "running");
  await expect(page.locator('[data-stage="upload"]')).toHaveAttribute("data-state", "done");
  await shot(page, info, "3-processing-batch-wait");
  // browser refresh during processing: the state comes from the server, not from the page
  await page.reload();
  await expect(page.getByTestId("task-state")).toHaveText("Waiting for batch run");
  await expect(page.locator('[data-stage="batch_wait"]')).toHaveAttribute("data-state", "running");
  expect((await page.request.get(`/api/v1/results/${failedId}`)).status()).toBe(409); // nothing fabricated
  await page.getByTestId("cancel").click();
  await expect(page.getByTestId("task-state")).toHaveText("Cancelled");
  await expect(page.getByText("Processing was stopped at your request")).toBeVisible();
  await expectNoHorizontalScroll(page);
});

test("fault injection: a broken batch result fails visibly instead of being shown", async ({ page }) => {
  const png = freshPng();
  await page.goto("/upload");
  await page.getByTestId("file-input").setInputFiles({ name: "broken-run.png", mimeType: "image/png", buffer: png });
  await page.getByTestId("start-translation").click();
  await page.waitForURL(/\/tasks\/[^/]+$/);
  await expect(page.getByTestId("task-state")).toHaveText("Waiting for batch run", { timeout: 30_000 });
  const imp = batchImport(brokenRunOutput(batchKey(png)), "fault-injection");
  expect(imp.released_tasks).toBe(1);
  await expect(page.getByTestId("task-state")).toHaveText("Failed", { timeout: 30_000 });
  await expect(page.getByText("Processing failed")).toBeVisible();
  await expect(page.getByText("inference_error", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/tasks\//); // never redirected to a result
});

test("batch inference: a page processed by the real Kaggle batch run appears with batch provenance", async ({ page }, info) => {
  const run = latestBatchRun();
  test.skip(!run, "no collected Kaggle batch_reconstruction run under runs/ (run automation/batch_bridge.py)");
  await page.goto("/upload");
  await page.getByTestId("file-input").setInputFiles(HOLDOUT);
  await page.getByTestId("start-translation").click();
  await page.waitForURL(/\/tasks\/[^/]+$/);
  // first time on this server: the page waits for the batch run, then the run is imported.
  // If an earlier task already brought this exact page's batch result in, it is reused at once.
  const waiting = page.getByTestId("task-state").filter({ hasText: "Waiting for batch run" });
  await expect(waiting.or(page.getByTestId("translated-viewer"))).toBeVisible({ timeout: 30_000 });
  if (await waiting.isVisible()) {
    const imp = batchImport(run!.dir, `techdoc-13-batch-reconstruction ${run!.version} (Kaggle CPU)`);
    expect(imp.released_tasks).toBe(1);
  }
  await page.waitForURL(/\/documents\/[^/]+$/, { timeout: 45_000 });
  const banner = page.getByTestId("provenance").first();
  await expect(banner).toHaveAttribute("data-mode", "batch");
  await expect(banner).toContainText("Batch inference — not live");
  await expect(banner).toContainText(`techdoc-13-batch-reconstruction ${run!.version}`);
  const viewer = page.getByTestId("translated-viewer");
  await expect(viewer).toContainText(DEVANAGARI);
  expect(await viewer.locator(".katex-display").count()).toBeGreaterThanOrEqual(1);
  await expect(viewer.locator("[data-math-error]")).toHaveCount(0);
  await expectImagesLoaded(page, '[data-testid="translated-viewer"] img');
  await shot(page, info, "4-workspace-batch");
});

test("a missing figure file degrades to a visible notice", async ({ page }) => {
  const fig = result.document.blocks.find((b) => b.type === "graph") as (ApiBlock & { source_asset?: string }) | undefined;
  expect(fig?.source_asset).toBeTruthy();
  rmSync(path.join(DATA, "results", taskId, fig!.source_asset!), { force: true });
  await page.goto(`/documents/${taskId}`);
  const block = page.locator(`[data-block="${fig!.block_id}"]`);
  await expect(block.locator("[data-asset-missing]")).toContainText("Image not available");
  await expect(page.getByTestId("translated-viewer")).toContainText(DEVANAGARI); // the rest still renders
});

test("backend unavailable: the app says so instead of hanging", async ({ page }) => {
  await page.goto(`${DEAD_BASE}/upload`);
  await expect(page.getByTestId("server-mode")).toContainText("The processing server is not reachable.");
  await page.getByTestId(`sample-${SAMPLE}`).click();
  await page.getByTestId("start-translation").click();
  await expect(page.getByTestId("upload-error")).toContainText("not reachable");
  await page.goto(`${DEAD_BASE}/documents/${"a".repeat(32)}`);
  await expect(page.getByText("Could not load this document")).toBeVisible();
});

test("keyboard: skip link, focus order and visible focus", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: /skip to/i });
  await expect(skip).toBeFocused();
  await expect(skip).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.locator("main#main")).toBeFocused();
  await page.goto(`/documents/${taskId}`);
  const locate = page.locator("[data-locate]").first();
  await locate.focus();
  await expect(locate).toHaveCSS("opacity", "1"); // hover-only controls appear on keyboard focus
  await page.keyboard.press("Enter");
  await expect(locate).toHaveAttribute("aria-pressed", "true");
});

test("automated accessibility scan (axe, WCAG 2.1 A/AA) finds no violations", async ({ page }) => {
  const pages = ["/", "/upload", `/documents/${taskId}`, `/documents/${taskId}/review`, `/documents/${taskId}/export`, "/recent"];
  const found: string[] = [];
  for (const url of pages) {
    await page.goto(url);
    await page.waitForLoadState("networkidle");
    const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    for (const v of r.violations)
      found.push(`${url} ${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
  }
  expect(found, found.join("\n")).toEqual([]);
});

test("recent documents lists this browser's uploads and deletes one", async ({ page }, info) => {
  expect(recentWritten.length, "upload page recorded both tasks").toBe(2);
  await page.addInitScript(([k, v]) => localStorage.setItem(k, v), [RECENT_KEY, JSON.stringify(recentWritten)] as const);
  await page.goto("/recent");
  const list = page.getByTestId("recent-list");
  await expect(list).toContainText(SAMPLE);
  await expect(list).toContainText("fresh-page.png");
  await expect(list).toContainText("Done · demo");
  await expect(list).toContainText("Cancelled");
  await expectNoHorizontalScroll(page);
  await shot(page, info, "7-recent");

  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Delete fresh-page.png" }).click();
  await expect(list).not.toContainText("fresh-page.png");
  expect((await page.request.get(`/api/v1/status/${failedId}`)).status()).toBe(404);
});
