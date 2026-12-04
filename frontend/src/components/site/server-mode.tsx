"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

/** States honestly what this deployment can do right now (from GET /ready). */
export function ServerMode({ className }: { className?: string }) {
  const q = useQuery({ queryKey: ["ready"], queryFn: api.ready, staleTime: 30_000, retry: 0 });
  let dot = "bg-line-strong";
  let text = "Checking the processing server…";
  if (q.isError) {
    dot = "bg-danger";
    text = "The processing server is not reachable.";
  } else if (q.data) {
    const d = q.data;
    if (d.live_inference_available) {
      dot = "bg-ok";
      text = "Live inference is available: new pages are processed on this server.";
    } else if (d.batch_queue_enabled) {
      dot = "bg-accent";
      text =
        "Batch mode: this server has no live model. New pages are queued for an offline batch run on private Kaggle notebooks and appear here when imported (usually within an hour once a run starts)." +
        (d.demo_results_available ? " Sample pages open immediately as labelled demo results." : "");
    } else if (d.demo_results_available) {
      dot = "bg-warn-line";
      text =
        "Demo mode: this server has no live model. It returns results precomputed for known sample pages; new pages are not processed here.";
    } else {
      dot = "bg-danger";
      text = "No inference provider is configured on this server; uploads will not be processed.";
    }
  }
  return (
    <p role="status" className={cn("flex max-w-[60ch] items-start gap-2 text-sm text-muted", className)}>
      <span aria-hidden className={cn("mt-1.5 size-2 shrink-0 rounded-full", dot)} />
      <span data-testid="server-mode">{text}</span>
    </p>
  );
}
