// Server-side only: imported exclusively by route handlers under src/app/api and src/app/backend.
/** Same-origin proxy to the FastAPI service. The target is read from TECHDOC_API_URL at request time
 *  (not at build time), so one build/image works against any backend. Bodies are streamed both ways.
 *  An optional TECHDOC_API_KEY is added server-side, so the key never reaches the browser. That key
 *  authenticates this server to the API; it is not a user credential: anyone who can reach this server
 *  can use the API through it. Keep the server private (it binds 127.0.0.1 by default). */
const HOP = new Set(["connection", "keep-alive", "transfer-encoding", "upgrade", "proxy-connection", "te", "trailer", "host"]);
const PASS_REQ = ["accept", "content-type", "content-length"];
/** Same limits as the API (TECHDOC_MAX_UPLOAD_MB, TECHDOC_MAX_PDF_MB for the PDF upload) plus multipart
 *  overhead; checked before streaming. */
const MAX_BODY = (Number(process.env.TECHDOC_MAX_UPLOAD_MB) || 15) * 2 ** 20 + 64 * 1024;
const MAX_PDF_BODY = (Number(process.env.TECHDOC_MAX_PDF_MB) || 50) * 2 ** 20 + 64 * 1024;

export function apiBase(): string {
  return (process.env.TECHDOC_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
}

export async function forward(req: Request, path: string): Promise<Response> {
  const src = new URL(req.url);
  const target = `${apiBase()}${path}${src.search}`;
  const headers = new Headers();
  for (const h of PASS_REQ) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  // X-Forwarded-For as received is client-controlled. Forward it only behind a reverse proxy that is
  // configured to overwrite/append it (TECHDOC_TRUST_FORWARDED=1); the API then uses the rightmost
  // untrusted hop. Otherwise the API rate-limits this server as one client.
  const xff = req.headers.get("x-forwarded-for");
  if (xff && process.env.TECHDOC_TRUST_FORWARDED === "1") headers.set("x-forwarded-for", xff);
  const len = Number(req.headers.get("content-length") ?? 0);
  const limit = path === "/api/v1/translate-pdf" ? MAX_PDF_BODY : MAX_BODY;
  if (len > limit) {
    return Response.json({ detail: `request body exceeds the ${Math.floor(limit / 2 ** 20)} MB limit` }, { status: 413 });
  }
  if (process.env.TECHDOC_API_KEY) headers.set("x-api-key", process.env.TECHDOC_API_KEY);
  const hasBody = req.method !== "GET" && req.method !== "HEAD";
  let res: Response;
  try {
    res = await fetch(target, {
      method: req.method,
      headers,
      body: hasBody ? req.body : undefined,
      // @ts-expect-error -- Node fetch needs duplex for a streamed request body
      duplex: hasBody ? "half" : undefined,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return Response.json({ detail: "the processing server is not reachable" }, { status: 502 });
  }
  const out = new Headers();
  res.headers.forEach((v, k) => {
    if (!HOP.has(k.toLowerCase()) && k.toLowerCase() !== "content-encoding") out.set(k, v);
  });
  out.set("cache-control", res.headers.get("cache-control") ?? "no-store");
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers: out });
}
