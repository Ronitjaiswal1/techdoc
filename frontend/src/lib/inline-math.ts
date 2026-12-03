/** Splits text into plain and math segments with the same rule as the Python pipeline
 *  (techdoc.layout.INLINE_MATH_RE): $$..$$, $..$ and \(..\), ignoring escaped dollars. */
const INLINE_MATH_RE = /(?<!\\)\$\$(.+?)(?<!\\)\$\$|(?<![\\$])\$([^$\n]+?)(?<!\\)\$|\\\((.+?)\\\)/gs;

export type Segment = { kind: "text"; value: string } | { kind: "math"; value: string; display: boolean };

export function splitInlineMath(text: string): Segment[] {
  const out: Segment[] = [];
  let last = 0;
  for (const m of text.matchAll(INLINE_MATH_RE)) {
    const start = m.index ?? 0;
    if (start > last) out.push({ kind: "text", value: text.slice(last, start) });
    const tex = (m[1] ?? m[2] ?? m[3] ?? "").trim();
    out.push({ kind: "math", value: tex, display: m[1] !== undefined });
    last = start + m[0].length;
  }
  if (last < text.length) out.push({ kind: "text", value: text.slice(last) });
  return out;
}
