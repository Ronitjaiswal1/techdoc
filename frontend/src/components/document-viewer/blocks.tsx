"use client";

import { ChevronDown, ImageIcon, LocateFixed } from "lucide-react";
import { useState } from "react";
import { MixedText, Tex } from "@/components/math/tex";
import { QualityWarning } from "@/components/quality-review/quality-warning";
import { CopyButton } from "@/components/translation/copy-button";
import type { EquationBlock as EqB, GraphBlock as GrB, TextBlock as TxB } from "@/lib/api";
import { cn } from "@/lib/utils";

export type ViewMode = "hindi" | "bilingual";

const FURNITURE = new Set(["header", "footer", "number", "page_number", "header_image", "footer_image"]);

type Common = { selected: boolean; onSelect: () => void; assetUrl: (rel?: string | null) => string | undefined };

function Frame({
  id,
  selected,
  onSelect,
  children,
  className,
  label,
}: {
  id: string;
  selected: boolean;
  onSelect: () => void;
  children: React.ReactNode;
  className?: string;
  label: string;
}) {
  // Clicking anywhere selects (mouse convenience); keyboard users use the explicit locate button,
  // so no interactive control is nested inside another one.
  return (
    <article
      id={`blk-${id}`}
      data-block={id}
      data-selected={selected || undefined}
      aria-label={label}
      onClick={onSelect}
      className={cn(
        "group relative -mx-3 scroll-mt-24 rounded-[var(--radius-md)] border border-transparent py-2 pl-3 pr-10 transition-colors",
        "hover:border-line hover:bg-surface-2/50",
        selected && "border-hl-line/60 bg-hl hover:bg-hl",
        className,
      )}
    >
      <button
        type="button"
        aria-label={`Show ${label.toLowerCase()} on the original page`}
        aria-pressed={selected}
        data-locate={id}
        onClick={(e) => {
          e.stopPropagation();
          onSelect();
        }}
        className={cn(
          "absolute right-1 top-1.5 grid size-8 place-items-center rounded-[var(--radius-sm)] text-muted hover:bg-surface-2 hover:text-ink",
          "opacity-0 focus-visible:opacity-100 group-hover:opacity-100",
          selected && "text-accent opacity-100",
        )}
      >
        <LocateFixed className="size-4" />
      </button>
      {children}
    </article>
  );
}

function CropToggle({ src, label }: { src?: string; label: string }) {
  const [open, setOpen] = useState(false);
  if (!src) return null;
  return (
    <div className="mt-1.5" onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        className="inline-flex items-center gap-1 text-xs text-muted hover:text-ink"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} />
        {label}
      </button>
      {open ? (
        // eslint-disable-next-line @next/next/no-img-element -- API asset
        <img src={src} alt={label} loading="lazy" className="mt-1.5 max-w-full rounded border border-dashed border-line-strong bg-white" />
      ) : null}
    </div>
  );
}

export function TextBlockView({ block: b, mode, selected, onSelect, assetUrl }: Common & { block: TxB; mode: ViewMode }) {
  const hi = b.translated_text;
  const furniture = FURNITURE.has(b.subtype ?? "");
  const heading = b.subtype === "paragraph_title" || b.subtype === "doc_title";
  const caption = b.subtype === "figure_title" || b.subtype === "table_title" || b.subtype === "chart_title";
  return (
    <Frame id={b.block_id} selected={selected} onSelect={onSelect} label={`Block ${b.order}, ${b.subtype ?? "text"}`} className={cn(furniture && "opacity-70")}>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          {hi ? (
            <MixedText
              text={hi}
              lang="hi"
              className={cn(
                "hindi block text-ink",
                heading && "font-semibold",
                b.subtype === "doc_title" && "text-2xl",
                b.subtype === "paragraph_title" && "text-xl",
                caption && "text-[0.95rem] text-ink-2",
                furniture && "text-sm text-muted",
              )}
            />
          ) : (
            <p className="text-sm italic text-muted">No Hindi text for this block — the English source is shown below.</p>
          )}
          {mode === "bilingual" || !hi ? (
            <MixedText text={b.source_text} lang="en" className="mt-1 block text-[0.92rem] leading-relaxed text-muted" />
          ) : null}
        </div>
        {hi ? <CopyButton value={hi} label="Copy Hindi text" className="-mr-1 opacity-0 group-hover:opacity-100 focus-visible:opacity-100" /> : null}
      </div>
      {b.translation_method === "spanwise" ? (
        <p className="mt-1 text-xs text-muted">Translated piece by piece around protected math (fallback) — read with care.</p>
      ) : null}
      {(b.warnings ?? []).length ? (
        <div className="mt-2 space-y-1">{b.warnings!.map((w, i) => <QualityWarning key={i} text={w} />)}</div>
      ) : null}
      {selected ? <CropToggle src={assetUrl(b.source_asset)} label="Show original crop" /> : null}
    </Frame>
  );
}

export function EquationBlockView({ block: b, selected, onSelect, assetUrl }: Common & { block: EqB }) {
  return (
    <Frame id={b.block_id} selected={selected} onSelect={onSelect} label={`Block ${b.order}, equation${b.equation_number ? ` (${b.equation_number})` : ""}`}>
      <div className="flex items-center gap-3">
        <Tex latex={b.latex} display className="min-w-0 flex-1" />
        {b.equation_number ? <span className="shrink-0 font-serif text-ink-2">({b.equation_number})</span> : null}
        <CopyButton value={b.latex} label="Copy LaTeX" className="shrink-0 opacity-0 group-hover:opacity-100 focus-visible:opacity-100" />
      </div>
      {selected ? (
        <pre className="mt-2 overflow-x-auto rounded-[var(--radius-sm)] bg-surface-2 px-3 py-2 font-mono text-xs text-ink-2" aria-label="Raw LaTeX">
          {b.latex}
        </pre>
      ) : null}
      {(b.warnings ?? []).map((w, i) => (
        <QualityWarning key={i} text={w} />
      ))}
      <CropToggle src={assetUrl(b.source_asset)} label="Compare with the original equation" />
    </Frame>
  );
}

export function FigureBlockView({ block: b, selected, onSelect, assetUrl, captionOrder }: Common & { block: GrB; captionOrder?: number }) {
  const src = assetUrl(b.asset_url) ?? assetUrl(b.source_asset);
  return (
    <Frame id={b.block_id} selected={selected} onSelect={onSelect} label={`Block ${b.order}, ${b.subtype ?? "figure"} from the original page`}>
      <figure className="my-1">
        {src ? (
          // eslint-disable-next-line @next/next/no-img-element -- API asset
          <img src={src} alt={`${b.subtype ?? "Figure"} cropped from the original page (block ${b.order})`} loading="lazy" className="mx-auto max-h-[480px] max-w-full rounded border border-line bg-white" />
        ) : (
          <div className="grid h-32 place-items-center rounded border border-dashed border-line-strong text-sm text-muted">
            <ImageIcon className="size-5" /> Image asset missing
          </div>
        )}
        <figcaption className="mt-1.5 text-center text-xs text-muted">
          {b.subtype === "table" ? "Table kept as an image (V1)" : "Original figure"}
          {captionOrder ? ` · caption: block ${captionOrder}` : ""}
        </figcaption>
      </figure>
      {(b.warnings ?? []).map((w, i) => (
        <QualityWarning key={i} text={w} />
      ))}
    </Frame>
  );
}
