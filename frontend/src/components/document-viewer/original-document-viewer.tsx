"use client";

import { Maximize, Minus, Plus } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { BoundingBoxOverlay } from "@/components/bounding-box/bounding-box-overlay";
import { Button } from "@/components/ui/button";
import type { Block } from "@/lib/api";

const STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];

/** Original page with zoom (buttons, +/- keys), pan (drag or scroll) and the bounding-box overlay.
 *  When the selection changes from the Hindi side, the selected region is scrolled into view. */
export function OriginalDocumentViewer({
  src,
  width,
  height,
  blocks,
  selected,
  overlay,
  onSelect,
}: {
  src: string;
  width: number;
  height: number;
  blocks: Block[];
  selected: string | null;
  overlay: boolean;
  onSelect: (id: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1); // 1 = fit to panel width
  const [fitW, setFitW] = useState(600);
  const drag = useRef<{ x: number; y: number; sl: number; st: number; moved: boolean } | null>(null);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setFitW(Math.max(200, el.clientWidth - 24)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const scale = (fitW * zoom) / width;

  useEffect(() => {
    const el = box.current;
    const b = blocks.find((x) => x.block_id === selected);
    if (!el || !b) return;
    const [x0, y0, x1, y1] = b.bbox as [number, number, number, number];
    const cx = ((x0 + x1) / 2) * scale + 12;
    const cy = ((y0 + y1) / 2) * scale + 12;
    const inView = cy > el.scrollTop + 40 && cy < el.scrollTop + el.clientHeight - 40 && cx > el.scrollLeft && cx < el.scrollLeft + el.clientWidth;
    if (!inView) el.scrollTo({ left: cx - el.clientWidth / 2, top: cy - el.clientHeight / 2, behavior: "smooth" });
  }, [selected, blocks, scale]);

  const step = useCallback((dir: 1 | -1) => {
    setZoom((z) => {
      const i = STEPS.findIndex((s) => s >= z - 1e-6);
      const j = Math.min(STEPS.length - 1, Math.max(0, (i < 0 ? STEPS.length - 1 : i) + dir));
      return STEPS[j]!;
    });
  }, []);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center gap-1 border-b border-line px-3">
        <span className="mr-auto text-xs font-medium uppercase tracking-wider text-muted">Original (English)</span>
        <Button size="icon" variant="ghost" aria-label="Zoom out" onClick={() => step(-1)} disabled={zoom <= STEPS[0]!}>
          <Minus />
        </Button>
        <span className="w-12 text-center text-xs tabular-nums text-ink-2" aria-live="polite" data-testid="zoom-level">
          {Math.round(zoom * 100)}%
        </span>
        <Button size="icon" variant="ghost" aria-label="Zoom in" onClick={() => step(1)} disabled={zoom >= STEPS[STEPS.length - 1]!}>
          <Plus />
        </Button>
        <Button size="icon" variant="ghost" aria-label="Fit to width" onClick={() => setZoom(1)}>
          <Maximize />
        </Button>
      </div>
      <div
        ref={box}
        tabIndex={0}
        aria-label="Original page; drag or use the scroll bars to pan, + and − to zoom"
        className="relative min-h-0 flex-1 cursor-grab overflow-auto bg-surface-2 p-3 active:cursor-grabbing"
        data-testid="original-viewer"
        onKeyDown={(e) => {
          if (e.key === "+" || e.key === "=") step(1);
          if (e.key === "-") step(-1);
          if (e.key === "0") setZoom(1);
        }}
        onPointerDown={(e) => {
          if (e.button !== 0 || !box.current) return;
          drag.current = { x: e.clientX, y: e.clientY, sl: box.current.scrollLeft, st: box.current.scrollTop, moved: false };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d || !box.current) return;
          const dx = e.clientX - d.x;
          const dy = e.clientY - d.y;
          if (Math.abs(dx) + Math.abs(dy) > 4) d.moved = true;
          if (d.moved) {
            box.current.scrollLeft = d.sl - dx;
            box.current.scrollTop = d.st - dy;
          }
        }}
        onPointerUp={() => {
          // keep the flag until the click event of this gesture has been suppressed
          setTimeout(() => (drag.current = null), 0);
        }}
        onClickCapture={(e) => {
          if (drag.current?.moved) e.stopPropagation();
        }}
      >
        <div className="relative mx-auto bg-white shadow-[var(--shadow-soft)]" style={{ width: width * scale, height: height * scale }}>
          {/* eslint-disable-next-line @next/next/no-img-element -- authenticated API asset; not optimisable */}
          <img src={src} alt="Original English page" draggable={false} className="block h-full w-full select-none" />
          <BoundingBoxOverlay blocks={blocks} width={width} height={height} selected={selected} visible={overlay} onSelect={onSelect} />
        </div>
      </div>
    </div>
  );
}
