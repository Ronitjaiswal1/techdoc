"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, PencilLine, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { MixedText } from "@/components/math/tex";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Segmented } from "@/components/ui/segmented";
import { api, MAX_EDIT_CHARS, type LayoutBox, type LayoutResponse } from "@/lib/api";
import { fitPage } from "@/lib/fit-layout";
import { cn } from "@/lib/utils";

/** The original page beside the Hindi page as the translated PDF prints it (same boxes, same font fitting).
 *  Click a block on either page to correct its Hindi; the Hindi page updates while you type, and the
 *  correction is used by the viewer and every PDF built after saving. Give it key={taskId} when the page can
 *  change, so the selection does not carry over to another page. */
export function PageCompare({ taskId, className }: { taskId: string; className?: string }) {
  const q = useQuery({
    queryKey: ["layout", taskId],
    queryFn: () => api.layout(taskId),
    staleTime: 30_000,
  });
  const [hover, setHover] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [pane, setPane] = useState<"original" | "hindi">("hindi");


  const select = useCallback(
    (b: LayoutBox) => {
      setSelected(b.block_id);
      setDraft(b.text ?? "");
      setPane("hindi");
    },
    [setSelected],
  );

  if (q.isError) {
    return (
      <Notice tone="danger" role="alert" title="Could not load the page layout" className={className}>
        {q.error.message}
      </Notice>
    );
  }
  const L = q.data;
  if (!L) {
    return (
      <div className={cn("grid gap-4 lg:grid-cols-2", className)} role="status" aria-label="Loading the page">
        <div className="aspect-[3/4] animate-pulse rounded-[var(--radius-md)] bg-surface-2" />
        <div className="hidden aspect-[3/4] animate-pulse rounded-[var(--radius-md)] bg-surface-2 lg:block" />
      </div>
    );
  }
  if (!L.image_url) {
    return (
      <Notice tone="warn" className={className}>
        The original page image is not available for this result.
      </Notice>
    );
  }

  const box = L.boxes.find((b) => b.block_id === selected) ?? null;
  const edited = L.boxes.filter((b) => b.edited).length;

  return (
    <div className={className}>
      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="mr-auto text-sm text-muted">
          <PencilLine aria-hidden className="mr-1.5 inline size-4 align-[-3px]" />
          Click a block to correct its Hindi.
          {edited ? (
            <>
              {" "}
              <span className="text-ok" data-testid="edited-count">
                {edited} block{edited === 1 ? "" : "s"} corrected
              </span>
            </>
          ) : null}
        </p>
        <Segmented
          label="Page shown"
          className="lg:hidden"
          value={pane}
          onChange={setPane}
          options={[
            { value: "original", label: "Original" },
            { value: "hindi", label: "Hindi" },
          ]}
        />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-2 lg:gap-6">
        <Pane label="Original" className={pane === "original" ? "block" : "hidden lg:block"}>
          <OriginalPage layout={L} hover={hover} selected={selected} onHover={setHover} onSelect={select} />
        </Pane>
        <Pane label="Hindi, as in the PDF" className={pane === "hindi" ? "block" : "hidden lg:block"}>
          <HindiPage layout={L} hover={hover} selected={selected} draft={draft} onHover={setHover} onSelect={select} />
        </Pane>
      </div>

      {box ? (
        <BlockEditor
          key={box.block_id}
          taskId={taskId}
          box={box}
          draft={draft ?? ""}
          onDraft={setDraft}
          onClose={() => {
            setSelected(null);
            setDraft(null);
          }}
        />
      ) : null}
    </div>
  );
}

function Pane({ label, className, children }: { label: string; className?: string; children: React.ReactNode }) {
  return (
    <figure className={cn("m-0 min-w-0", className)}>
      <figcaption className="text-eyebrow mb-2 text-muted">{label}</figcaption>
      {children}
    </figure>
  );
}

const pct = (v: number, of: number) => `${(100 * v) / of}%`;
const place = (b: LayoutBox, L: LayoutResponse): React.CSSProperties => ({
  left: pct(b.x0, L.width),
  top: pct(b.y0, L.height),
  width: pct(b.x1 - b.x0, L.width),
  height: pct(b.y1 - b.y0, L.height),
});

type PageProps = {
  layout: LayoutResponse;
  hover: string | null;
  selected: string | null;
  onHover: (id: string | null) => void;
  onSelect: (b: LayoutBox) => void;
};

function Paper({
  layout: L,
  children,
  ...rest
}: {
  layout: LayoutResponse;
  children: React.ReactNode;
} & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      role="group"
      {...rest}
      className="relative w-full overflow-hidden rounded-[var(--radius-sm)] border border-line bg-white shadow-[var(--shadow-soft)]"
      style={{ aspectRatio: `${L.width} / ${L.height}` }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- authenticated API asset; not optimisable */}
      <img src={L.image_url!} alt="" draggable={false} className="absolute inset-0 block h-full w-full select-none" />
      {children}
    </div>
  );
}

function outline(on: { hover: boolean; selected: boolean }) {
  return on.selected
    ? "outline outline-2 outline-accent z-10"
    : on.hover
      ? "outline outline-2 outline-accent/45 z-10"
      : "outline-none";
}

function OriginalPage({ layout: L, hover, selected, onHover, onSelect }: PageProps) {
  return (
    <Paper layout={L} aria-label="Original page" data-testid="compare-original">
      {L.boxes.map((b) => (
        <button
          key={b.block_id}
          type="button"
          tabIndex={-1}
          aria-hidden
          className={cn(
            "absolute scroll-mt-20 cursor-pointer rounded-[2px]",
            outline({
              hover: hover === b.block_id,
              selected: selected === b.block_id,
            }),
          )}
          style={place(b, L)}
          onMouseEnter={() => onHover(b.block_id)}
          onMouseLeave={() => onHover(null)}
          onClick={() => onSelect(b)}
        />
      ))}
    </Paper>
  );
}

function HindiPage({ layout: L, hover, selected, draft, onHover, onSelect }: PageProps & { draft: string | null }) {
  const ref = useRef<HTMLDivElement>(null);
  const hint = useId();
  const [width, setWidth] = useState(0);
  const [fonts, setFonts] = useState(0);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => setWidth(Math.round(entries[0]?.contentRect.width ?? 0)));
    ro.observe(el);
    void document.fonts?.ready.then(() => setFonts((n) => n + 1));
    return () => ro.disconnect();
  }, []);

  useLayoutEffect(() => {
    if (ref.current && width) fitPage(ref.current, 2);
  }, [L, draft, selected, width, fonts]);

  return (
    <div ref={ref}>
      <span id={hint} hidden>
        Opens the editor to correct this block
      </span>
      <Paper layout={L} aria-label="Hindi page" data-testid="compare-hindi" lang="hi">
        {L.boxes.map((b) => {
          const isSel = selected === b.block_id;
          const text = isSel && draft !== null ? draft : (b.text ?? "");
          // an edit with text always covers its block, as in the PDF
          const covered = isSel && draft !== null ? !!draft.trim() || b.covered : b.covered;
          const on = { hover: hover === b.block_id, selected: isSel };
          if (!covered) {
            return (
              <button
                key={b.block_id}
                type="button"
                aria-label={`Add a translation: ${b.source_text.slice(0, 80)}`}
                aria-describedby={hint}
                data-block={b.block_id}
                title={b.keep_reason ? `Kept as in the original: ${b.keep_reason}` : undefined}
                className={cn("absolute scroll-mt-20 cursor-pointer rounded-[2px]", outline(on))}
                style={place(b, L)}
                onMouseEnter={() => onHover(b.block_id)}
                onMouseLeave={() => onHover(null)}
                onClick={() => onSelect(b)}
              />
            );
          }
          return (
            <button
              key={b.block_id}
              type="button"
              aria-describedby={hint}
              data-block={b.block_id}
              data-fit-box={b.kind}
              data-src={b.measure_text}
              data-edited={b.edited || undefined}
              className={cn(
                "absolute block scroll-mt-20 cursor-pointer overflow-hidden p-0 text-left align-top",
                outline(on),
                b.edited && !on.selected && "shadow-[inset_2px_0_0_var(--ok)]",
              )}
              style={{ ...place(b, L), background: L.background }}
              onMouseEnter={() => onHover(b.block_id)}
              onMouseLeave={() => onHover(null)}
              onClick={() => onSelect(b)}
            >
              <span
                className={cn(
                  "block font-hindi leading-[1.35] text-[#111] [overflow-wrap:anywhere]",
                  b.kind === "heading" ? "font-bold" : "text-justify",
                )}
              >
                <MixedText text={text} />
              </span>
            </button>
          );
        })}
      </Paper>
    </div>
  );
}

function BlockEditor({
  taskId,
  box,
  draft,
  onDraft,
  onClose,
}: {
  taskId: string;
  box: LayoutBox;
  draft: string;
  onDraft: (t: string) => void;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const id = useId();
  const area = useRef<HTMLTextAreaElement>(null);
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    area.current?.focus({ preventScroll: true });
    // keep the block in view above this panel, so the live preview can be seen while typing
    const el = document.querySelector(`[data-testid=compare-hindi] [data-block="${CSS.escape(box.block_id)}"]`);
    const top = panel.current?.getBoundingClientRect().top;
    if (el && top !== undefined) {
      const r = el.getBoundingClientRect();
      if (r.top < 0 || r.bottom > top - 12) el.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }, [box.block_id]);

  const save = useMutation({
    mutationFn: (text: string | null) => api.editBlock(taskId, box.block_id, text),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["layout", taskId] }),
        qc.invalidateQueries({ queryKey: ["result", taskId] }),
        qc.invalidateQueries({ queryKey: ["pdf-job"] }),
      ]);
      onClose();
    },
  });

  const machine = box.machine_text ?? (box.edited ? null : box.text) ?? "";
  const changed = draft.trim() !== (box.text ?? "").trim();
  const tooLong = draft.length > MAX_EDIT_CHARS;

  return (
    <section
      ref={panel}
      aria-labelledby={`${id}-t`}
      data-testid="block-editor"
      className="sticky bottom-3 z-20 mt-4 rounded-[var(--radius-lg)] border border-line bg-surface p-4 shadow-[0_8px_32px_rgba(29,31,36,0.14)] sm:p-5"
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && changed && draft.trim() && !tooLong) save.mutate(draft);
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={`${id}-t`} className="text-sm font-medium text-ink">
          Correct this block
        </h3>
        {box.edited ? <Badge tone="ok">Corrected</Badge> : <Badge>Machine translation</Badge>}
        {!box.covered && box.keep_reason ? (
          <span className="text-xs text-muted">Kept as in the original: {box.keep_reason}</span>
        ) : null}
      </div>

      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <div className="min-w-0">
          <p className="text-eyebrow mb-1.5 text-muted">English</p>
          <div className="max-h-40 overflow-auto rounded-[var(--radius-sm)] bg-surface-2 px-3 py-2 text-sm leading-relaxed text-ink-2">
            <MixedText text={box.source_text} lang="en" />
          </div>
        </div>
        <div className="min-w-0">
          <label htmlFor={`${id}-a`} className="text-eyebrow mb-1.5 block text-muted">
            Hindi
          </label>
          <textarea
            id={`${id}-a`}
            ref={area}
            lang="hi"
            value={draft}
            onChange={(e) => onDraft(e.target.value)}
            rows={3}
            aria-invalid={tooLong || undefined}
            aria-describedby={`${id}-h`}
            data-testid="block-editor-text"
            className="hindi block max-h-60 min-h-24 w-full resize-y rounded-[var(--radius-sm)] border border-line-strong bg-surface px-3 py-2 text-ink outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent/30"
          />
          <p id={`${id}-h`} className={cn("mt-1 text-xs", tooLong ? "text-danger" : "text-muted")}>
            {tooLong
              ? `Too long: ${draft.length} of ${MAX_EDIT_CHARS} characters.`
              : "The Hindi page updates as you type. Ctrl+Enter saves, Esc closes."}
          </p>
        </div>
      </div>

      {save.isError ? (
        <Notice tone="danger" role="alert" title="Could not save" className="mt-3">
          {save.error.message}
        </Notice>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button
          variant="primary"
          size="sm"
          disabled={!changed || !draft.trim() || tooLong || save.isPending}
          onClick={() => save.mutate(draft)}
          data-testid="block-editor-save"
        >
          {save.isPending ? <Loader2 className="animate-spin" /> : null} Save correction
        </Button>
        {box.edited ? (
          <Button
            variant="secondary"
            size="sm"
            disabled={save.isPending}
            onClick={() => save.mutate(null)}
            data-testid="block-editor-revert"
          >
            <RotateCcw /> Back to machine translation
          </Button>
        ) : null}
        <Button variant="ghost" size="sm" onClick={onClose}>
          Cancel
        </Button>
        {box.edited && machine ? (
          <details className="basis-full text-xs text-muted">
            <summary className="cursor-pointer">Machine translation</summary>
            <p lang="hi" className="hindi mt-1 text-sm text-ink-2">
              <MixedText text={machine} />
            </p>
          </details>
        ) : null}
      </div>
    </section>
  );
}
