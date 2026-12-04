"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Ban, Loader2, Upload } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";
import { ProcessingTimeline } from "@/components/processing/processing-timeline";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { hasResult, useTaskStatus } from "@/hooks/use-task";
import { api, ApiError } from "@/lib/api";
import { formatBytes, formatTime } from "@/lib/utils";

const STATE_TONE = { queued: "neutral", processing: "accent", completed: "ok", partial: "warn", failed: "danger", cancelled: "neutral" } as const;
const STATE_TEXT = {
  queued: "Waiting for a worker",
  processing: "Processing",
  completed: "Completed",
  partial: "Completed with warnings",
  failed: "Failed",
  cancelled: "Cancelled",
} as const;

export default function TaskPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const q = useTaskStatus(id);
  const s = q.data;
  const cancel = useMutation({
    mutationFn: () => api.cancel(id),
    onSettled: () => qc.invalidateQueries({ queryKey: ["status", id] }),
  });

  useEffect(() => {
    if (hasResult(s)) router.replace(`/documents/${id}`);
  }, [s, id, router]);

  if (q.isError) {
    const notFound = q.error instanceof ApiError && q.error.status === 404;
    return (
      <Shell>
        <Notice tone="danger" role="alert" title={notFound ? "No such task" : "Could not load the task"}>
          {notFound ? "This link does not match a task on this server (it may have been deleted after the retention period)." : q.error.message}
        </Notice>
      </Shell>
    );
  }
  if (!s) {
    return (
      <Shell>
        <p role="status" className="flex items-center gap-2 text-muted">
          <Loader2 className="size-4 animate-spin" /> Loading task…
        </p>
      </Shell>
    );
  }

  const active = s.status === "queued" || s.status === "processing";
  return (
    <Shell>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="font-serif text-3xl text-ink">{s.filename ?? "Document"}</h1>
        <Badge tone={STATE_TONE[s.status]} data-testid="task-state">
          {s.status === "queued" && s.batch_state === "waiting" ? "Waiting for batch run" : STATE_TEXT[s.status]}
        </Badge>
      </div>
      <p className="mt-1 text-sm text-muted">
        {s.input.width && s.input.height ? `${s.input.width} × ${s.input.height} px · ` : ""}
        {formatBytes(s.input.bytes)} · submitted {formatTime(s.created_at)}
        {s.attempts > 1 ? ` · attempt ${s.attempts} of ${s.max_attempts}` : ""}
      </p>

      <div className="mt-8 grid gap-10 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <section aria-labelledby="stages-h">
          <h2 id="stages-h" className="sr-only">
            Stages
          </h2>
          <div aria-live="polite">
            <ProcessingTimeline status={s} />
          </div>
          {active ? (
            <p className="mt-6 text-sm text-muted">
              Progress: {s.progress.percent}% of pipeline stages finished. This page updates on its own; you can leave and come back
              later through <Link className="underline" href="/recent">Recent</Link>.
            </p>
          ) : null}
        </section>

        <section aria-label="Actions and messages" className="space-y-4">
          {s.status === "failed" && s.error ? <FailureNotice category={s.error.category} message={s.error.message} /> : null}
          {s.status === "queued" && s.batch_state === "waiting" ? (
            <div data-testid="batch-wait">
            <Notice title="Queued for batch inference">
              <p>
                This server has no live model, so the page is waiting for the next offline batch run. The operator starts
                runs on private Kaggle notebooks; the models then process this exact page, and the result is imported and shown
                here, labelled <strong>Batch inference</strong>.
              </p>
              <p className="mt-2">
                Privacy: only the page image is sent, named by its content hash — not its file name. Cancel to withdraw it before a
                run starts.
              </p>
            </Notice>
            </div>
          ) : null}
          {s.status === "cancelled" ? <Notice title="Cancelled">Processing was stopped at your request. Nothing was saved.</Notice> : null}
          {s.cancel_requested && active ? (
            <Notice role="status" title="Cancelling">
              The current stage cannot be interrupted; processing stops when it finishes.
            </Notice>
          ) : null}
          <div className="flex flex-wrap gap-3">
            {active ? (
              <Button variant="danger" onClick={() => cancel.mutate()} disabled={cancel.isPending || s.cancel_requested} data-testid="cancel">
                <Ban /> Cancel
              </Button>
            ) : null}
            {hasResult(s) ? (
              <Button asChild variant="primary">
                <Link href={`/documents/${id}`}>
                  Open document <ArrowRight />
                </Link>
              </Button>
            ) : null}
            {s.status === "failed" || s.status === "cancelled" ? (
              <Button asChild variant="secondary">
                <Link href="/upload">
                  <Upload /> Upload another page
                </Link>
              </Button>
            ) : null}
          </div>
          {s.attempt_history.length > 1 ? (
            <details className="text-sm text-muted">
              <summary className="cursor-pointer">Attempt history ({s.attempt_history.length})</summary>
              <ul className="mt-2 space-y-1">
                {s.attempt_history.map((a) => (
                  <li key={a.n}>
                    #{a.n}: {a.outcome ?? "running"}
                    {a.error_category ? ` — ${a.error_category}` : ""}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </section>
      </div>
    </Shell>
  );
}

function FailureNotice({ category, message }: { category: string; message?: string | null }) {
  if (category === "no_live_provider") {
    return (
      <Notice tone="warn" role="alert" title="This server cannot process new pages">
        <p>
          No live model is running here, and this exact image has no precomputed batch result. Nothing was generated for it — we
          don’t show made-up output.
        </p>
        <p className="mt-2">
          You can try one of the <Link href="/upload">sample pages</Link>, or run the page through the batch pipeline (Kaggle
          notebooks) and import the result.
        </p>
        {message ? <p className="mt-2 text-xs opacity-80" data-testid="error-detail">{message}</p> : null}
      </Notice>
    );
  }
  return (
    <Notice tone="danger" role="alert" title="Processing failed">
      <p>
        <span className="font-mono text-xs">{category}</span>
        {message ? ` — ${message}` : ""}
      </p>
      {category === "lease_expired" ? <p className="mt-2">The worker stopped responding on every attempt. Try again later.</p> : null}
    </Notice>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-[1100px] px-4 py-10 sm:px-6">{children}</div>;
}
