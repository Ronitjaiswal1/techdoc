"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Kind = "checking" | "live" | "batch" | "demo" | "none" | "offline";

const DOT: Record<Kind, string> = {
  checking: "bg-line-strong",
  live: "bg-ok",
  batch: "bg-accent",
  demo: "bg-warn-line",
  none: "bg-danger",
  offline: "bg-danger",
};

/** What this deployment can do right now (from GET /ready), in a short and a full form. */
export function useServerMode(): { kind: Kind; short: string; long: string } {
  const q = useQuery({ queryKey: ["ready"], queryFn: api.ready, staleTime: 30_000, retry: 0 });
  if (q.isError) return { kind: "offline", short: "Offline", long: "The processing server is not reachable." };
  const d = q.data;
  if (!d) return { kind: "checking", short: "Checking…", long: "Checking the processing server." };
  if (d.live_inference_available)
    return { kind: "live", short: "Live", long: "Live inference: new pages are processed on this server's GPU." };
  if (d.batch_queue_enabled)
    return {
      kind: "batch",
      short: "Batch mode",
      long:
        "Batch mode: no live model here. New pages are queued for an offline run on private Kaggle notebooks and appear when imported." +
        (d.demo_results_available ? " Sample pages open immediately as labelled demo results." : ""),
    };
  if (d.demo_results_available)
    return {
      kind: "demo",
      short: "Demo mode",
      long: "Demo mode: no live model here. Only the sample pages return results (stored from an earlier verified run).",
    };
  return { kind: "none", short: "No model", long: "No inference provider is configured; uploads will not be processed." };
}

/** Compact status pill for the header. The full explanation is in the tooltip and for screen readers. */
export function ServerMode({ className }: { className?: string }) {
  const m = useServerMode();
  return (
    <span
      role="status"
      title={m.long}
      className={cn(
        "inline-flex h-8 items-center gap-2 rounded-full border border-line bg-surface px-3 text-xs font-medium text-ink-2",
        className,
      )}
    >
      <span aria-hidden className={cn("size-2 rounded-full", DOT[m.kind], m.kind === "live" && "shadow-[0_0_0_3px_var(--ok-bg)]")} />
      <span data-testid="server-mode">
        {m.short}
        <span className="sr-only"> — {m.long}</span>
      </span>
    </span>
  );
}
