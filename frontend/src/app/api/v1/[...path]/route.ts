import { forward } from "@/lib/server/proxy";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

type Ctx = { params: Promise<{ path: string[] }> };
const handle = async (req: Request, { params }: Ctx) =>
  forward(req, `/api/v1/${(await params).path.map(encodeURIComponent).join("/")}`);

export { handle as GET, handle as POST, handle as PUT, handle as DELETE };
