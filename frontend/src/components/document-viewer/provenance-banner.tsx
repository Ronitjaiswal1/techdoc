import { Info } from "lucide-react";
import type { ResultResponse } from "@/lib/api";
import { MODE, modeOf } from "@/lib/mode";
import { cn, formatTime } from "@/lib/utils";

/** States where this result came from: live, batch (offline, this upload) or demo (precomputed sample). */
export function ProvenanceBanner({ provenance, className }: { provenance: ResultResponse["provenance"]; className?: string }) {
  const mode = modeOf(provenance.mode, provenance.live) ?? "demo";
  if (mode === "live") {
    return (
      <p
        className={cn("flex items-center gap-1.5 text-xs text-muted", className)}
        data-testid="provenance"
        data-mode="live"
        title={`${MODE.live.summary} Provider: ${provenance.provider} (${provenance.source}).`}
      >
        <span aria-hidden className="size-1.5 rounded-full bg-ok" />
        <span>
          <span className="font-medium text-ink-2">{MODE.live.label}</span> · {formatTime(provenance.produced_at)}
        </span>
      </p>
    );
  }
  const tone = mode === "batch" ? "border-accent/40 bg-accent/5 text-ink-2" : "border-warn-line bg-warn-bg text-warn";
  return (
    <p
      role="note"
      className={cn("flex items-start gap-2 rounded-[var(--radius-sm)] border px-3 py-2 text-xs", tone, className)}
      data-testid="provenance"
      data-mode={mode}
    >
      <Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span>
        {mode === "batch" ? (
          <>
            <span className="font-medium">Batch inference — not live.</span> The models ran on this exact page in an offline
            run, {provenance.source}; the result was imported on {formatTime(provenance.produced_at)}. Timings refer to that run.
          </>
        ) : (
          <>
            <span className="font-medium">Demo result — not processed for this upload.</span> This exact image is a known sample
            page; the output stored from {provenance.source} is shown. Timings refer to that run.
          </>
        )}
      </span>
    </p>
  );
}
