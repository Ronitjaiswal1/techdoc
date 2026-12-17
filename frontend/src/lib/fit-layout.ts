/** Font fitting for the layout preview: the same rules as FIT_JS in src/techdoc_api/pdfjobs.py, which prints the
 *  translated PDF (keep the two the same):
 *   1. a block's original print size is estimated as the largest serif size at which its English text fills the
 *      block's box; the Hindi is never set larger than that, so a short heading does not balloon to fill its box;
 *   2. body paragraphs on a page share one size, the median of their fitted sizes (a paragraph that needs a
 *      smaller size to fit keeps it).
 *  Boxes are elements with `data-fit-box` ("heading" | "body") and `data-src` (the English text used to estimate
 *  the print size); the text to size is the box's first element child. */

const MIN = 4;
const MAX = 72;

function search(lo: number, hi: number, ok: (s: number) => boolean) {
  if (hi <= lo) return lo;
  if (ok(hi)) return hi;
  while (hi - lo > 0.25) {
    const m = (lo + hi) / 2;
    if (ok(m)) lo = m;
    else hi = m;
  }
  return lo;
}

function median(a: number[]) {
  if (!a.length) return 0;
  const s = [...a].sort((x, y) => x - y);
  const k = Math.floor(s.length / 2);
  return s.length % 2 ? s[k]! : (s[k - 1]! + s[k]!) / 2;
}

export function fitPage(page: HTMLElement, minSize = MIN) {
  const boxes = Array.from(page.querySelectorAll<HTMLElement>("[data-fit-box]"));
  if (!boxes.length) return;
  const meas = document.createElement("div");
  meas.style.cssText =
    'position:absolute;left:-10000px;top:0;visibility:hidden;font-family:"Times New Roman",Times,serif;line-height:1.2;overflow-wrap:anywhere';
  document.body.appendChild(meas);
  const eng = new Map<HTMLElement, number>();
  const size = new Map<HTMLElement, number>();
  try {
    for (const box of boxes) {
      const h = box.clientHeight;
      meas.style.width = `${box.clientWidth}px`;
      meas.textContent = box.dataset.src ?? "";
      eng.set(
        box,
        search(minSize, Math.min(MAX, h), (s) => {
          meas.style.fontSize = `${s}px`;
          return meas.scrollHeight <= h + 0.5;
        }),
      );
    }
  } finally {
    meas.remove();
  }
  const body = boxes.filter((b) => b.dataset.fitBox === "body");
  const base = median(body.map((b) => eng.get(b)!));
  for (const box of boxes) {
    const f = box.firstElementChild as HTMLElement | null;
    if (!f) continue;
    let max = eng.get(box)!;
    if (box.dataset.fitBox === "body" && base) max = Math.min(max, base * 1.1);
    const s = search(minSize, Math.max(minSize, max), (v) => {
      f.style.fontSize = `${v}px`;
      return f.scrollHeight <= box.clientHeight + 0.5 && f.scrollWidth <= box.clientWidth + 0.5;
    });
    f.style.fontSize = `${s}px`;
    size.set(box, s);
  }
  const target = median(body.map((b) => size.get(b)!));
  for (const b of body) {
    if (size.get(b)! > target) (b.firstElementChild as HTMLElement).style.fontSize = `${target}px`;
  }
}
