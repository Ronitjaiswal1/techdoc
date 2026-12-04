import { forward } from "@/lib/server/proxy";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export const GET = (req: Request) => forward(req, "/health");
