// Server-side only: imported exclusively by route handlers under src/app/api and src/app/backend.
/** Same-origin proxy to the FastAPI service. The target is read from TECHDOC_API_URL at request time
 *  (not at build time), so one build/image works against any backend. Bodies are streamed both ways.
 *  An optional TECHDOC_API_KEY is added server-side, so the key never reaches the browser. */
const HOP = new Set(["connection", "keep-alive", "transfer-encoding", "upgrade", "proxy-connection", "te", "trailer", "host"]);
const PASS_REQ = ["accept", "content-type", "content-length", "x-forwarded-for"];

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
