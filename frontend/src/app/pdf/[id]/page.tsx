"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, Check, CheckCircle2, Circle, Download, FileText, Loader2, X } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { PageCompare } from "@/components/compare/page-compare";
import { Notice } from "@/components/ui/notice";
import { api, ApiError, type PdfJobResponse } from "@/lib/api";
import { cn } from "@/lib/utils";

type PageStatus = PdfJobResponse["pages"][number]["status"];
const PAGE: Record<PageStatus, { text: string; icon: React.ReactNode; tone: string }> = {
  queued: {
    text: "Waiting",
    icon: <Circle className="size-3" />,
    tone: "text-muted",
  },
  processing: {
    text: "Translating…",
    icon: <Loader2 className="size-4 animate-spin" />,
    tone: "text-accent",
  },
  completed: {
    text: "Done",
    icon: <Check className="size-4" />,
    tone: "text-ok",
  },
  partial: {
    text: "Done · with notes",
    icon: <Check className="size-4" />,
    tone: "text-ok",
  },
  failed: {
    text: "Failed",
    icon: <X className="size-4" />,
    tone: "text-danger",
  },
  cancelled: {
    text: "Cancelled",
    icon: <X className="size-4" />,
    tone: "text-muted",
  },
  deleted: {
    text: "Deleted",
    icon: <X className="size-4" />,
    tone: "text-muted",
  },
};

export default function PdfJobPage() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery({
    queryKey: ["pdf-job", id],
    queryFn: () => api.pdfJob(id),
    refetchInterval: (query) => (query.state.data && query.state.data.status !== "processing" ? false : 2000),
  });
  const j = q.data;
  const [dl, setDl] = useState<DlState>({
    busy: false,
    attempt: 0,
    error: null,
  });

  if (q.isError) {
    const notFound = q.error instanceof ApiError && q.error.status === 404;
    return (
      <Shell>
        <Notice tone="danger" role="alert" title={notFound ? "No such PDF job" : "Could not load the PDF job"}>
          {notFound ? "This link does not match a PDF job on this server." : q.error.message}
        </Notice>
      </Shell>
    );
  }
  if (!j) {
    return (
      <Shell>
        <p role="status" className="flex items-center gap-2 text-muted">
          <Loader2 className="size-4 animate-spin" /> Loading…
        </p>
      </Shell>
    );
  }

  const pct = Math.round((100 * j.pages_finished) / Math.max(1, j.pages_total));
  const running = j.status === "processing";
  const current = j.pages.find((p) => p.status === "processing")?.page ?? j.pages_finished + 1;
  const left = j.pages_total - j.pages_finished;
  const head = running
    ? {
        icon: <Loader2 className="size-5 animate-spin" />,
        tone: "bg-accent-soft text-accent",
        title: `Translating page ${Math.min(current, j.pages_total)} of ${j.pages_total}`,
        sub: `Roughly a minute per page, so about ${left} min left. This page updates by itself; you can also come back later from History.`,
      }
    : j.status === "completed"
      ? {
          icon: <CheckCircle2 className="size-5" />,
          tone: "bg-ok-bg text-ok",
          title: "Your Hindi PDF is ready",
          sub: "Same pages and layout as your PDF. The text is in Hindi; equations, figures and tables are as in the original.",
        }
      : j.status === "partial"
        ? {
            icon: <AlertTriangle className="size-5" />,
            tone: "bg-warn-bg text-warn",
            title: `${j.pages_translated} of ${j.pages_total} pages translated`,
            sub: "The PDF is ready. Pages that failed are included untranslated, with a note.",
          }
        : {
            icon: <X className="size-5" />,
            tone: "bg-danger-bg text-danger",
            title: "The translation failed",
            sub: "No page could be translated. Open a page below for details.",
          };

  const donePages = j.pages.filter((p) => p.status === "completed" || p.status === "partial");

  return (
    <Shell after={donePages.length ? <ComparePages pages={donePages} /> : null}>
      <p className="text-eyebrow text-muted">PDF translation</p>
      <h1 className="text-title mt-2 flex min-w-0 items-center gap-3 text-ink">
        <FileText aria-hidden className="size-6 shrink-0 text-muted" />
        <span className="truncate" title={j.filename}>
          {j.filename}
        </span>
      </h1>
      <p className="mt-1 text-sm text-muted">
        {j.pages_total} page{j.pages_total === 1 ? "" : "s"}
      </p>

      <section
        aria-live="polite"
        className="mt-8 overflow-hidden rounded-[var(--radius-lg)] border border-line bg-surface shadow-[var(--shadow-soft)]"
      >
        <div className="p-5 sm:p-6">
          <div className="flex items-start gap-4">
            <span aria-hidden className={cn("grid size-10 shrink-0 place-items-center rounded-full", head.tone)}>
              {head.icon}
            </span>
            <div className="min-w-0">
              <h2 className="text-[17px] font-medium text-ink" data-testid="pdf-state">
                {head.title}
              </h2>
              <p className="mt-1 text-sm leading-relaxed text-muted">{head.sub}</p>
            </div>
          </div>

          <div className="mt-6">
            <div className="flex justify-between text-xs text-muted">
              <span>
                {j.pages_finished} of {j.pages_total} pages finished
              </span>
              <span>{pct}%</span>
            </div>
            <div
              className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-2"
              role="progressbar"
              aria-label="Pages finished"
              aria-valuenow={pct}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div
                className={cn(
                  "h-full rounded-full transition-[width] duration-500",
                  j.status === "failed" ? "bg-danger" : "bg-accent",
                )}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>

          <div className="mt-6 flex flex-col gap-2 sm:flex-row">
            {j.download_ready ? (
              <Button asChild variant="primary" size="lg" className="sm:min-w-56">
                <a
                  href={api.pdfDownloadUrl(j.job_id)}
                  download={hindiName(j.filename)}
                  data-testid="pdf-download"
                  aria-disabled={dl.busy}
                  onClick={(e) => {
                    e.preventDefault();
                    if (!dl.busy) void saveWithRetry(j.job_id, hindiName(j.filename), setDl);
                  }}
                >
                  {dl.busy ? <Loader2 className="animate-spin" /> : <Download />}
                  {dl.busy
                    ? dl.attempt > 1
                      ? `Connection dropped, retrying (${dl.attempt}/${TRIES})…`
                      : "Preparing…"
                    : "Download Hindi PDF"}
                </a>
              </Button>
            ) : (
              <Button variant="primary" size="lg" disabled className="sm:min-w-56">
                <Download /> Download Hindi PDF
              </Button>
            )}
            <Button asChild variant="secondary" size="lg">
              <Link href="/">Translate another</Link>
            </Button>
          </div>
          {dl.error ? (
            <Notice tone="danger" role="alert" title="Download failed" className="mt-4">
              {dl.error}
            </Notice>
          ) : null}
        </div>

        <ol aria-label="Pages" className="divide-y divide-line border-t border-line">
          {j.pages.map((p) => {
            const st = PAGE[p.status];
            const done = p.status === "completed" || p.status === "partial";
            return (
              <li key={p.task_id} className="flex items-center gap-4 px-5 py-3 sm:px-6" data-testid={`pdf-page-${p.page}`}>
                <span className="w-16 shrink-0 text-sm font-medium text-ink">Page {p.page}</span>
                <span className={cn("flex min-w-0 flex-1 items-center gap-2 text-sm", st.tone)}>
                  <span aria-hidden className="grid size-4 place-items-center">
                    {st.icon}
                  </span>
                  <span className="truncate" title={p.error ?? undefined}>
                    {st.text}
                    {p.error ? <span className="text-muted"> · {p.error}</span> : null}
                  </span>
                </span>
                <Link
                  className={cn(
                    "inline-flex items-center gap-1 rounded-[var(--radius-sm)] text-sm underline-offset-4 hover:underline",
                    done ? "text-accent" : "text-muted",
                  )}
                  href={done ? `/documents/${p.task_id}` : `/tasks/${p.task_id}`}
                  aria-label={`${done ? "Open" : "Details of"} page ${p.page}`}
                >
                  {done ? "Open" : "Details"} <ArrowRight className="size-3.5" />
                </Link>
              </li>
            );
          })}
        </ol>
      </section>
    </Shell>
  );
}

const TRIES = 4;

function hindiName(filename: string) {
  return `${filename.replace(/\.pdf$/i, "")}.hi.pdf`;
}

type DlState = { busy: boolean; attempt: number; error: string | null };

/** Fetch the PDF ourselves so a dropped connection (common on a free tunnel) is retried instead of landing
 *  the browser on an error page; then hand the bytes to the browser as a normal file download. */
async function saveWithRetry(jobId: string, name: string, set: (s: DlState) => void) {
  let last = "";
  for (let attempt = 1; attempt <= TRIES; attempt++) {
    set({ busy: true, attempt, error: null });
    try {
      const res = await fetch(api.pdfDownloadUrl(jobId), { cache: "no-store" });
      const type = res.headers.get("content-type") ?? "";
      if (res.ok && type.includes("application/pdf")) {
        const url = URL.createObjectURL(await res.blob());
        const a = document.createElement("a");
        a.href = url;
        a.download = name;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
        set({ busy: false, attempt: 0, error: null });
        return;
      }
      if (res.status >= 400 && res.status < 500) {
        // not a connection problem: the server says no (job missing, not ready); retrying will not help
        const body = await res.json().catch(() => null);
        set({
          busy: false,
          attempt: 0,
          error: body?.detail ?? `The server answered HTTP ${res.status}.`,
        });
        return;
      }
      last = `HTTP ${res.status}`;
    } catch (e) {
      last = e instanceof Error ? e.message : String(e);
    }
    if (attempt < TRIES) await new Promise((r) => setTimeout(r, 2000 * attempt));
  }
  set({
    busy: false,
    attempt: 0,
    error: `Could not reach the server after ${TRIES} tries (${last}). The link may have dropped; wait a moment and press Download again.`,
  });
}

function Shell({ children, after }: { children: React.ReactNode; after?: React.ReactNode }) {
  return (
    <div className="container-page py-10 sm:py-14">
      <div className="max-w-[760px]">{children}</div>
      {after}
    </div>
  );
}

type DonePage = PdfJobResponse["pages"][number];

/** Original and Hindi pages side by side, one page at a time; corrections made here go into the PDF. */
function ComparePages({ pages }: { pages: DonePage[] }) {
  const [page, setPage] = useState(pages[0]?.page ?? 1);
  const cur = pages.find((p) => p.page === page) ?? pages[0];
  if (!cur) return null;
  return (
    <section aria-labelledby="compare-title" className="mt-14 border-t border-line pt-10" data-testid="pdf-compare">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <div className="mr-auto">
          <h2 id="compare-title" className="text-section text-ink">
            Compare &amp; correct
          </h2>
          <p className="mt-1 max-w-[60ch] text-sm text-muted">
            Each page beside its Hindi version, laid out as in the PDF. Corrections are saved and used in the next download.
          </p>
        </div>
        {pages.length > 1 ? (
          <div role="group" aria-label="Page" className="flex max-w-full flex-wrap gap-1">
            {pages.map((p) => (
              <button
                key={p.task_id}
                type="button"
                aria-pressed={p.page === cur.page}
                onClick={() => setPage(p.page)}
                data-testid={`compare-page-${p.page}`}
                className={cn(
                  "h-9 min-w-9 rounded-[var(--radius-sm)] border px-2.5 text-sm tabular-nums transition-colors",
                  p.page === cur.page
                    ? "border-accent bg-accent text-accent-ink"
                    : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink",
                )}
              >
                {p.page}
              </button>
            ))}
          </div>
        ) : null}
      </div>
      <PageCompare key={cur.task_id} taskId={cur.task_id} className="mt-6" />
    </section>
  );
}
