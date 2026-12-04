/** The three operating modes a result can come from. Every screen that shows a result or the
 *  server's capability uses these words, so a demo or batch result is never mistaken for live. */
export type Mode = "live" | "batch" | "demo";

export const MODE: Record<Mode, { label: string; badge: string; summary: string }> = {
  live: {
    label: "Live inference",
    badge: "live",
    summary: "The models ran on this upload on this server just now.",
  },
  batch: {
    label: "Batch inference",
    badge: "batch",
    summary:
      "The models ran on this exact upload in an offline batch run (private Kaggle notebooks); the result was imported afterwards. Real output — not live.",
  },
  demo: {
    label: "Demo result",
    badge: "demo",
    summary:
      "A result precomputed earlier for a known sample page, matched by identical bytes. Nothing was run for this upload.",
  },
};

export const modeOf = (m: string | null | undefined, live?: boolean | null): Mode | null =>
  m === "live" || m === "batch" || m === "demo" ? m : live === true ? "live" : live === false ? "demo" : null;
