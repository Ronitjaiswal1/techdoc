"use client";

import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileImage, FileText, Trash2 } from "lucide-react";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { api, HAS_RESULT, TERMINAL, type PdfJobResponse, type TaskSummary } from "@/lib/api";
import { MODE, modeOf } from "@/lib/mode";
import { readRecent, removeRecent, type RecentEntry } from "@/lib/recent";
import { formatTime } from "@/lib/utils";

const TONE = { queued: "neutral", processing: "accent", completed: "ok", partial: "warn", failed: "danger", cancelled: "neutral" } as const;
const TEXT = {
  queued: "Waiting",
  processing: "Translating",
  completed: "Done",
  partial: "Done · with notes",
  failed: "Failed",
  cancelled: "Cancelled",
} as const;

let snapshot: RecentEntry[] | null = null;
const listeners = new Set<() => void>();
function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => listeners.delete(cb);
}
function getSnapshot() {
  if (snapshot === null) snapshot = readRecent();
  return snapshot;
}
function refresh() {
  snapshot = readRecent();
  listeners.forEach((l) => l());
}
const EMPTY: RecentEntry[] = [];

export default function RecentPage() {
  const recent = useSyncExternalStore(subscribe, getSnapshot, () => EMPTY);
  const pages = recent.filter((r) => r.kind !== "pdf");
  const pdfs = recent.filter((r) => r.kind === "pdf");
  const ids = pages.map((r) => r.id);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["tasks", ids], queryFn: () => api.tasks(ids), enabled: ids.length > 0 });
  const pdfQ = useQueries({
    queries: pdfs.map((p) => ({ queryKey: ["pdf-job", p.id], queryFn: () => api.pdfJob(p.id), retry: 0 })),
  });
  const pdfById = new Map<string, { data?: PdfJobResponse; gone: boolean }>(
    pdfs.map((p, i) => [p.id, { data: pdfQ[i]?.data, gone: Boolean(pdfQ[i]?.isError) }]),
  );
  const byId = new Map((q.data?.tasks ?? []).map((t) => [t.task_id, t]));
  const del = useMutation({
    mutationFn: async (e: RecentEntry) => {
      // PDF jobs have no delete endpoint: they are only removed from this list (their pages expire with retention)
      const t = e.kind === "pdf" ? undefined : byId.get(e.id);
      if (t && TERMINAL.includes(t.status)) await api.remove(e.id);
    },
    onSettled: (_d, _e, e) => {
      removeRecent(e.id);
      refresh();
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
  });

  return (
    <div className="container-page py-10 sm:py-14">
      <div className="max-w-[760px]">
        <h1 className="text-title text-ink">History</h1>
        <p className="mt-2 text-sm text-muted">
          Documents translated in this browser. There are no accounts: anyone with a document’s link can open it, and results are
          deleted from the server after the retention period.
        </p>

        {recent.length === 0 ? (
          <div className="mt-8 rounded-[var(--radius-lg)] border border-dashed border-line-strong px-6 py-12 text-center">
            <p className="font-medium text-ink">Nothing here yet</p>
            <p className="mt-1 text-sm text-muted">Documents you translate will be listed here.</p>
            <Button asChild variant="primary" className="mt-5">
              <Link href="/">Translate a document</Link>
            </Button>
          </div>
        ) : (
          <>
            {q.isError ? (
              <Notice tone="danger" role="alert" className="mt-6">
                {q.error.message}
              </Notice>
            ) : null}
            <ul
              className="mt-8 divide-y divide-line overflow-hidden rounded-[var(--radius-lg)] border border-line bg-surface shadow-[var(--shadow-soft)]"
              data-testid="recent-list"
            >
              {recent.map((e) => {
                const isPdf = e.kind === "pdf";
                const t: TaskSummary | undefined = isPdf ? undefined : byId.get(e.id);
                const job = isPdf ? pdfById.get(e.id) : undefined;
                const href = isPdf ? `/pdf/${e.id}` : t && HAS_RESULT.includes(t.status) ? `/documents/${e.id}` : `/tasks/${e.id}`;
                const Icon = isPdf ? FileText : FileImage;
                let badge: React.ReactNode = null;
                if (isPdf) {
                  if (job?.data)
                    badge = (
                      <Badge tone={TONE[job.data.status]}>
                        {job.data.status === "processing"
                          ? `${job.data.pages_finished}/${job.data.pages_total} pages`
                          : TEXT[job.data.status]}
                      </Badge>
                    );
                  else if (job?.gone) badge = <Badge>No longer on server</Badge>;
                } else if (t) {
                  const m = modeOf(t.mode, t.live);
                  badge = (
                    <Badge tone={TONE[t.status]}>
                      {t.status === "queued" && t.batch_state === "waiting" ? "Waiting for batch run" : TEXT[t.status]}
                      {m && m !== "live" && HAS_RESULT.includes(t.status) ? ` · ${MODE[m].badge}` : ""}
                    </Badge>
                  );
                } else if (!q.isLoading) badge = <Badge>No longer on server</Badge>;
                return (
                  <li key={e.id} className="flex items-center gap-3 px-4 py-3 sm:px-5">
                    <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-[var(--radius-sm)] bg-surface-2 text-muted">
                      <Icon className="size-4" />
                    </span>
                    <Link href={href} className="min-w-0 flex-1 rounded-sm hover:text-accent">
                      <span className="block truncate font-medium text-ink">{e.filename}</span>
                      <span className="block text-xs text-muted">
                        {isPdf ? "PDF" : "Page"} · {formatTime(e.createdAt)}
                      </span>
                    </Link>
                    {badge}
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${e.filename}`}
                      disabled={del.isPending || (t ? !TERMINAL.includes(t.status) : false)}
                      onClick={() => {
                        const what = isPdf ? "from this list" : "from the server and this list";
                        if (confirm(`Delete “${e.filename}” ${what}?`)) del.mutate(e);
                      }}
                    >
                      <Trash2 />
                    </Button>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
