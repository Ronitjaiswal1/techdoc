// Capture README screenshots and GIF frames from a running techdoc web app.
// Usage: node scripts/readme-shots.mjs <base-url> <out-dir>
// Only open-licence pages are used (arXiv CC BY 4.0 + synthetic pages).
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const [base = "http://127.0.0.1:3010", out = "readme-shots"] = process.argv.slice(2);
mkdirSync(`${out}/frames`, { recursive: true });
const DOC = "76ad2b66e1cc460aabfd84c0b3f8b207"; // arXiv:2612.04355 p5, processed live on the laptop GPU
const PHYS = "0a36d8644afd4a569621dfff81b3e683"; // arXiv:2611.31162 p3 (two columns), live
const PDF = "7533c1c1168644f4896fc5c78910cd0d"; // arXiv:2611.31162 pp3-5 -> Hindi PDF
const now = new Date().toISOString();
const recent = JSON.stringify([
  { id: PDF, filename: "shaderous_p3-5.pdf", createdAt: now, kind: "pdf" },
  { id: DOC, filename: "arxiv_cs_rank_p5.jpg", createdAt: now, kind: "page" },
  { id: PHYS, filename: "arxiv_physics_2col_eq_p3.jpg", createdAt: now, kind: "page" },
]);

const browser = await chromium.launch({ channel: "msedge" });
async function context(width, height, theme = "light") {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
  await ctx.addInitScript(([s, t]) => {
    localStorage.setItem("techdoc.recent.v1", s);
    localStorage.setItem("techdoc.theme", t);
  }, [recent, theme]);
  return ctx;
}
async function go(p, path) {
  await p.goto(base + path, { waitUntil: "networkidle" }).catch(() => {});
  await p.waitForTimeout(1500);
}
let frame = 0;
async function shot(p, name, { full = false, gif = true } = {}) {
  await p.screenshot({ path: `${out}/${name}.png`, fullPage: full });
  if (gif) await p.screenshot({ path: `${out}/frames/${String(frame++).padStart(2, "0")}-${name}.png` });
  console.log("saved", name);
}
async function click(p, testId) {
  const el = p.getByTestId(testId).first();
  if (await el.count()) { await el.click(); await p.waitForTimeout(1200); return true; }
  console.log("missing", testId); return false;
}

// desktop, light
const ctx = await context(1440, 900);
const p = await ctx.newPage();
await go(p, "/"); await shot(p, "01-landing");
await go(p, `/tasks/${DOC}`); await shot(p, "02-processing");
await go(p, `/documents/${DOC}`); await click(p, "mode-hindi"); await shot(p, "03-workspace-hindi");
// hover a translated block to show the two-way source mapping
const block = p.locator("[data-block-id]").nth(3);
if (await block.count()) { await block.hover(); await p.waitForTimeout(600); await block.click(); await p.waitForTimeout(800); await shot(p, "04-workspace-mapping"); }
await click(p, "mode-bilingual"); await shot(p, "05-workspace-bilingual");
await click(p, "mode-layout"); await p.waitForTimeout(1500); await shot(p, "06-workspace-page");
await go(p, `/documents/${PHYS}`); await click(p, "mode-layout"); await p.waitForTimeout(1500); await shot(p, "07-two-column-page");
await go(p, `/documents/${DOC}/review`); await shot(p, "08-review");
await go(p, `/documents/${DOC}/export`); await shot(p, "09-export");
await go(p, `/pdf/${PDF}`); await shot(p, "10-pdf-job");
await p.mouse.wheel(0, 900); await p.waitForTimeout(1200); await shot(p, "11-pdf-compare");
await go(p, "/recent"); await shot(p, "12-recent", { gif: false });
await ctx.close();

// dark mode + mobile (README only, not in the GIF)
const dark = await context(1440, 900, "dark");
const d = await dark.newPage();
await go(d, `/documents/${DOC}`); await click(d, "mode-hindi"); await shot(d, "13-dark-workspace", { gif: false });
await dark.close();
const mob = await context(390, 844);
const m = await mob.newPage();
await go(m, `/documents/${DOC}`); await shot(m, "14-mobile-workspace", { gif: false });
await mob.close();
await browser.close();
