"use client";

import type { Block } from "@/lib/api";
import { cn } from "@/lib/utils";

const TYPE_CLASS: Record<Block["type"], string> = {
  text: "stroke-accent/50",
  equation: "stroke-ok/70",
  graph: "stroke-warn-line",
};

/** SVG overlay in the page's own pixel coordinates (viewBox = original image size), so boxes stay
 *  aligned at any zoom. Each region is a keyboard-focusable button that selects its block. */
export function BoundingBoxOverlay({
  blocks,
  width,
  height,
  selected,
  visible,
  onSelect,
}: {
  blocks: Block[];
  width: number;
  height: number;
  selected: string | null;
  visible: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="absolute inset-0 h-full w-full"
      role="group"
      aria-label="Detected regions on the original page"
    >
      {blocks.map((b) => {
        const [x0, y0, x1, y1] = b.bbox as [number, number, number, number];
        const isSel = b.block_id === selected;
        if (!visible && !isSel) return null;
        return (
          <g
            key={b.block_id}
            role="button"
            tabIndex={0}
            aria-label={`Region ${b.order}: ${b.type}${b.subtype ? ` (${b.subtype})` : ""}`}
            aria-pressed={isSel}
            data-region={b.block_id}
            className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-[var(--focus)]"
            onClick={() => onSelect(b.block_id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect(b.block_id);
              }
            }}
          >
            <rect
              x={x0}
              y={y0}
              width={Math.max(1, x1 - x0)}
              height={Math.max(1, y1 - y0)}
              vectorEffect="non-scaling-stroke"
              className={cn(
                "transition-[fill,stroke-width] duration-150",
                isSel ? "fill-hl stroke-hl-line" : cn("fill-transparent hover:fill-hl", TYPE_CLASS[b.type]),
              )}
              strokeWidth={isSel ? 2.5 : 1.25}
              rx={2}
            />
            {visible ? (
              <text
                x={x0 + 4}
                y={y0 + 4}
                dominantBaseline="hanging"
                className={cn("pointer-events-none select-none fill-accent font-sans", isSel && "font-semibold")}
                style={{ fontSize: Math.max(12, width / 90) }}
              >
                {b.order}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}
