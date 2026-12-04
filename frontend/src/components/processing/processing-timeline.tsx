import { Check, Circle, Loader2, X } from "lucide-react";
import type { StatusResponse } from "@/lib/api";
import { cn, formatSeconds, formatTime } from "@/lib/utils";

const LABELS: Record<string, string> = {
  upload: "Upload received",
  parse: "Layout, text OCR and formula OCR",
  translation: "Translation to Hindi",
  reconstruction: "Reconstruction",
  validation: "Validation",
  import: "Load batch result",
  batch_wait: "Waiting for a batch run",
  remote: "Remote inference",
};
const NOTES: Record<string, string> = {
  parse: "One PP-StructureV3 pass; on a CPU this takes from about a minute to over ten minutes for dense pages.",
  translation: "IndicTrans2, block by block, with equations and numbers locked.",
  import: "The result a batch run produced for this exact image is checked (schema, assets) and loaded.",
  batch_wait: "No live model on this server: the page is queued for an offline run on private Kaggle notebooks, started by the operator. This usually takes 20–60 minutes once started; you can close this page.",
};

/** Renders only what the backend recorded: finished stages, the running stage, and real block counts. */
export function ProcessingTimeline({ status }: { status: StatusResponse }) {
  const current = status.stages.filter((s) => s.attempt === status.attempts || s.name === "upload" || s.name === "batch_wait");
  const byName = new Map(current.map((s) => [s.name, s]));
  const terminal = ["completed", "partial", "failed", "cancelled"].includes(status.status);
  const failed = status.status === "failed" || status.status === "cancelled";
  return (
    <ol className="relative space-y-0" aria-label="Processing stages">
      {status.progress.plan.map((name, i) => {
        const st = byName.get(name);
        const done = st?.state === "done";
        const running = st?.state === "running" && !terminal;
        const stopped = !done && terminal && failed && (running || st?.state === "running" || i === firstUndone(status));
        const tr = name === "translation" && status.progress.translation;
        return (
          <li key={name} className="relative flex gap-4 pb-6 last:pb-0" data-stage={name} data-state={done ? "done" : running ? "running" : stopped ? "stopped" : "pending"}>
            {i < status.progress.plan.length - 1 ? (
              <span aria-hidden className={cn("absolute left-[13px] top-7 h-[calc(100%-1.5rem)] w-px", done ? "bg-accent/50" : "bg-line")} />
            ) : null}
            <span
              aria-hidden
              className={cn(
                "relative z-10 grid size-7 shrink-0 place-items-center rounded-full border text-xs",
                done && "border-accent bg-accent text-accent-ink",
                running && "border-accent bg-accent-soft text-accent",
                stopped && "border-danger bg-danger-bg text-danger",
                !done && !running && !stopped && "border-line-strong bg-surface text-muted",
              )}
            >
              {done ? <Check className="size-4" /> : running ? <Loader2 className="size-4 animate-spin" /> : stopped ? <X className="size-4" /> : <Circle className="size-2.5" />}
            </span>
            <div className="min-w-0 pt-0.5">
              <p className={cn("font-medium", done || running ? "text-ink" : "text-muted")}>
                {LABELS[name] ?? name}
                <span className="sr-only">{done ? " — finished" : running ? " — in progress" : stopped ? " — stopped" : " — not started"}</span>
              </p>
              <p className="text-sm text-muted">
                {done && st?.seconds != null ? `Finished in ${formatSeconds(st.seconds)}` : null}
                {running && tr ? `${tr.blocks_done} of ${tr.blocks_total} text blocks translated` : null}
                {running && !tr ? (name === "batch_wait" && st ? `Queued since ${formatTime(st.started_at)}` : "In progress") : null}
              </p>
              {(running || (!done && !terminal)) && NOTES[name] ? <p className="mt-0.5 text-xs text-muted">{NOTES[name]}</p> : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function firstUndone(s: StatusResponse): number {
  const done = new Set(s.progress.stages_done);
  return s.progress.plan.findIndex((n) => !done.has(n));
}
