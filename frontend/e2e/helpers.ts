import { expect, type Page, type TestInfo } from "@playwright/test";
import { crc32, deflateSync } from "node:zlib";

/** A valid grayscale PNG with random noise: guaranteed not to be in the batch index. */
export function freshPng(w = 400, h = 300): Buffer {
  const raw = Buffer.alloc((w + 1) * h);
  for (let y = 0; y < h; y++) {
    raw[y * (w + 1)] = 0;
    for (let x = 1; x <= w; x++) raw[y * (w + 1) + x] = 200 + Math.floor(Math.random() * 55);
  }
  const chunk = (type: string, data: Buffer) => {
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type, "ascii"), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(td) >>> 0);
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0);
  ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 0; // grayscale
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", ihdr),
    chunk("IDAT", deflateSync(raw)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

/** Full-page screenshot kept as evidence (e2e-results/screens/<project>-<name>.png). */
export async function shot(page: Page, info: TestInfo, name: string) {
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `e2e-results/screens/${info.project.name}-${name}.png`, fullPage: true });
}

/** No horizontal page overflow at the current viewport. */
export async function expectNoHorizontalScroll(page: Page) {
  const { sw, cw } = await page.evaluate(() => ({
    sw: document.documentElement.scrollWidth,
    cw: document.documentElement.clientWidth,
  }));
  expect(sw, "page must not scroll horizontally").toBeLessThanOrEqual(cw + 1);
}

/** Every <img> inside the locator has actually decoded. */
export async function expectImagesLoaded(page: Page, selector: string) {
  await page.waitForFunction(
    (sel) => [...document.querySelectorAll<HTMLImageElement>(sel)].every((i) => i.complete),
    selector,
  );
  const bad = await page.$$eval(selector, (imgs) =>
    (imgs as HTMLImageElement[]).filter((i) => i.naturalWidth === 0).map((i) => i.src),
  );
  expect(bad, "images that failed to load").toEqual([]);
}
