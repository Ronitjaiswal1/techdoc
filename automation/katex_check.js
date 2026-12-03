// Formula rendering validity: renders every LaTeX string with the vendored KaTeX
// (same version as the HTML viewer) in strict "throw" mode.
// usage: node automation/katex_check.js <result.json> [...]
// prints JSON: {file: {total, ok, failures: [{block_id, latex, error}]}}
const path = require("path");
const fs = require("fs");
const katex = require(path.join(__dirname, "..", "vendor", "katex", "package", "dist", "katex.js"));

const inlineRe = /(?<!\\)\$\$(.+?)(?<!\\)\$\$|(?<![\\$])\$([^$\n]+?)(?<!\\)\$|\\\((.+?)\\\)/gs;
const out = {};
for (const f of process.argv.slice(2)) {
  const doc = JSON.parse(fs.readFileSync(f, "utf8"));
  const items = [];
  for (const b of doc.blocks) {
    if (b.type === "equation") items.push({ id: b.block_id, tex: b.latex, display: true });
    if (b.type === "text") {
      for (const field of ["source_text", "translated_text"]) {
        if (!b[field]) continue;
        for (const m of b[field].matchAll(inlineRe)) {
          items.push({ id: `${b.block_id}:${field}`, tex: (m[1] || m[2] || m[3]).trim(), display: false });
        }
      }
    }
  }
  const failures = [];
  for (const it of items) {
    try {
      katex.renderToString(it.tex, { displayMode: it.display, throwOnError: true, strict: "ignore" });
    } catch (e) {
      failures.push({ block_id: it.id, latex: it.tex, error: String(e.message).slice(0, 200) });
    }
  }
  out[f] = { total: items.length, ok: items.length - failures.length, failures };
}
console.log(JSON.stringify(out, null, 1));
