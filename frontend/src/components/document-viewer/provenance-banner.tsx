import { Info } from "lucide-react";
import type { ResultResponse } from "@/lib/api";
import { cn, formatTime } from "@/lib/utils";

/** States where this result came from. Batch results are never presented as live processing. */
export function ProvenanceBanner({ provenance, className }: { provenance: ResultResponse["provenance"]; className?: string }) {
  if (provenance.live) {
    return (
      <p className={cn("text-xs text-muted", className)} data-testid="provenance">
        Processed live by <span className="font-medium">{provenance.provider}</span> ({provenance.source}) · {formatTime(provenance.produced_at)}
      </p>
    );
  }
  return (
    <p
      role="note"
      className={cn("flex items-start gap-2 rounded-[var(--radius-sm)] border border-warn-line bg-warn-bg px-3 py-2 text-xs text-warn", className)}
      data-testid="provenance"
    >
      <Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span>
        <span className="font-medium">Precomputed batch result — not live processing.</span> This exact image was processed earlier by{" "}
        {provenance.source}; the stored output is shown. Timings refer to that run.
      </span>
    </p>
  );
}
