"use client";

import { useEffect, useRef } from "react";
import type { Block, DocumentResult } from "@/lib/api";
import { EquationBlockView, FigureBlockView, TextBlockView, type ViewMode } from "./blocks";

/** Hindi reconstruction in reading order. Scrolls the selected block into view when the
 *  selection comes from the original page. */
export function TranslatedDocumentViewer({
  doc,
  mode,
  selected,
  onSelect,
  assetUrl,
}: {
  doc: DocumentResult;
  mode: ViewMode;
  selected: string | null;
  onSelect: (id: string) => void;
  assetUrl: (rel?: string | null) => string | undefined;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const blocks = [...doc.blocks].sort((a, b) => a.order - b.order) as Block[];
  const orderOf = new Map(blocks.map((b) => [b.block_id, b.order]));

  useEffect(() => {
    if (!selected || !scroller.current) return;
    const el = scroller.current.querySelector<HTMLElement>(`[data-block="${selected}"]`);
    if (!el) return;
    const r = el.getBoundingClientRect();
    const pr = scroller.current.getBoundingClientRect();
    if (r.top < pr.top + 8 || r.bottom > pr.bottom - 8) el.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [selected]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center border-b border-line px-4 sm:px-6">
        <span className="text-xs font-medium uppercase tracking-wider text-muted">
          {mode === "bilingual" ? "Hindi with English source" : "Hindi"}
        </span>
      </div>
      <div ref={scroller} className="min-h-0 flex-1 overflow-auto px-4 py-4 sm:px-8" data-testid="translated-viewer">
        <div className="mx-auto max-w-[72ch] space-y-1">
          {blocks.map((b) => {
            const common = { selected: b.block_id === selected, onSelect: () => onSelect(b.block_id), assetUrl };
            if (b.type === "text") return <TextBlockView key={b.block_id} block={b} mode={mode} {...common} />;
            if (b.type === "equation") return <EquationBlockView key={b.block_id} block={b} {...common} />;
            return (
              <FigureBlockView
                key={b.block_id}
                block={b}
                captionOrder={b.caption_block_id ? orderOf.get(b.caption_block_id) : undefined}
                {...common}
              />
            );
          })}
        </div>
      </div>
    </div>
  );
}
