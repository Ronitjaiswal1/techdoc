"use client";

import { ArrowLeft, CheckCircle2, Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo } from "react";
import { MixedText, Tex } from "@/components/math/tex";
import { ProvenanceBanner } from "@/components/document-viewer/provenance-banner";
import { QualityWarning, warningCategory } from "@/components/quality-review/quality-warning";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { hasResult, useTaskResult, useTaskStatus } from "@/hooks/use-task";
import type { Block, EquationBlock } from "@/lib/api";
import { formatSeconds } from "@/lib/utils";

const METRIC_LABELS: Record<string, string> = {
  preprocessing_sec: "Preprocessing",
  parse_combined_sec: "Layout + OCR + formula OCR (one pass)",
  translation_sec: "Translation",
  reconstruction_sec: "Reconstruction",
  total_latency_sec: "Total (excl. model loading)",
  model_init_sec: "Parser model loading",
  translation_model_init_sec: "Translation model loading",
};

export default function ReviewPage() {
  const { id } = useParams<{ id: string }>();
  const status = useTaskStatus(id);
  const result = useTaskResult(id, hasResult(status.data));

  const analysis = useMemo(() => {
    const r = result.data;
    if (!r) return null;
    const blocks = [...r.document.blocks].sort((a, b) => a.order - b.order) as Block[];
    const groups = new Map<string, { block: Block | null; text: string }[]>();
    for (const w of r.document.warnings ?? []) {
      const k = warningCategory(w);
      groups.set(k, [...(groups.get(k) ?? []), { block: null, text: w }]);
    }
    for (const b of blocks)
      for (const w of b.warnings ?? []) {
        const k = warningCategory(w);
        groups.set(k, [...(groups.get(k) ?? []), { block: b, text: w }]);
      }
    const flagged = new Set(blocks.filter((b) => (b.warnings ?? []).length).map((b) => b.block_id));
    return {
      blocks,
      groups: [...groups.entries()].sort((a, b) => b[1].length - a[1].length),
      flagged,
      equations: blocks.filter((b): b is EquationBlock => b.type === "equation"),
      text: blocks.filter((b) => b.type === "text").length,
      figures: blocks.filter((b) => b.type === "graph").length,
    };
  }, [result.data]);

  if (status.isError || result.isError)
    return (
      <Wrap>
        <Notice tone="danger" role="alert" title="Could not load this document">
          {(status.error ?? result.error)?.message}
        </Notice>
      </Wrap>
    );
  if (!result.data || !analysis)
    return (
      <Wrap>
        <p role="status" className="flex items-center gap-2 text-muted">
          <Loader2 className="size-4 animate-spin" /> Loading…
        </p>
      </Wrap>
    );

  const r = result.data;
  const doc = r.document;
  const asset = (rel?: string | null) => (rel ? r.asset_urls[rel] : undefined);
  const m = doc.metrics as Record<string, unknown>;
  const metrics = Object.keys(METRIC_LABELS)
    .filter((k) => typeof m[k] === "number")
    .map((k) => [k, m[k] as number] as const);
  const flaggedText = analysis.blocks.filter((b) => b.type === "text" && analysis.flagged.has(b.block_id));
  const stages = status.data?.stages.filter((s) => s.state === "done" && s.seconds != null && s.name !== "upload") ?? [];
  const mv = (doc.model_versions ?? {}) as Record<string, unknown>;
  const tr = (mv.translation ?? {}) as Record<string, unknown>;

  return (
    <Wrap>
      <Button asChild variant="link" size="sm">
        <Link href={`/documents/${id}`}>
          <ArrowLeft /> Back to the document
        </Link>
      </Button>
      <h1 className="mt-2 font-serif text-3xl text-ink">Quality review</h1>
      <p className="mt-1 text-ink-2">{r.task.filename}</p>
      <ProvenanceBanner provenance={r.provenance} className="mt-4" />

      <section aria-labelledby="summary-h" className="mt-8">
        <h2 id="summary-h" className="font-serif text-xl text-ink">
          Summary
        </h2>
        <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-4">
          <Stat label="Status" value={doc.status} />
          <Stat label="Blocks" value={`${analysis.blocks.length} (${plural(analysis.text, "text block")}, ${plural(analysis.equations.length, "equation")}, ${plural(analysis.figures, "figure")})`} />
          <Stat label="Blocks without warnings" value={`${analysis.blocks.length - analysis.flagged.size} of ${analysis.blocks.length}`} />
          <Stat label="Warnings" value={String(analysis.groups.reduce((n, g) => n + g[1].length, 0))} />
        </dl>
        <p className="mt-3 max-w-[75ch] text-sm text-muted">
          “Without warnings” means every automatic check passed (protected math and numbers present, Hindi script, length,
          repetition, glossary). It is not a human verification of meaning — that has not been done for any result yet.
        </p>
      </section>

      <section aria-labelledby="warn-h" className="mt-10">
        <h2 id="warn-h" className="font-serif text-xl text-ink">
          Warnings by category
        </h2>
        {analysis.groups.length === 0 ? (
          <p className="mt-3 flex items-center gap-2 text-sm text-ok">
            <CheckCircle2 className="size-4" /> No automatic check raised a warning.
          </p>
        ) : (
          <div className="mt-4 space-y-6">
            {analysis.groups.map(([cat, items]) => (
              <div key={cat}>
                <h3 className="flex items-center gap-2 font-medium text-ink">
                  {cat} <Badge>{items.length}</Badge>
                </h3>
                <ul className="mt-2 space-y-2">
                  {items.map((it, i) => (
                    <li key={i} className="grid gap-1 sm:grid-cols-[8rem_1fr]">
                      <span className="text-xs text-muted">
                        {it.block ? (
                          <Link className="underline" href={`/documents/${id}#blk-${it.block.block_id}`}>
                            Block {it.block.order} · {it.block.type}
                          </Link>
                        ) : (
                          "Whole page"
                        )}
                      </span>
                      <QualityWarning text={it.text} />
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="eq-h" className="mt-10">
        <h2 id="eq-h" className="font-serif text-xl text-ink">
          Formula review
        </h2>
        <p className="mt-1 text-sm text-muted">Rendered LaTeX next to the crop it was recognised from. Compare them by eye.</p>
        {analysis.equations.length === 0 ? (
          <p className="mt-3 text-sm text-muted">No display equations were detected on this page.</p>
        ) : (
          <ul className="mt-4 divide-y divide-line rounded-[var(--radius-md)] border border-line bg-surface">
            {analysis.equations.map((e) => (
              <li key={e.block_id} className="grid gap-4 p-4 md:grid-cols-2" data-testid="formula-row">
                <div className="min-w-0">
                  <p className="text-xs text-muted">
                    Block {e.order}
                    {e.equation_number ? ` · (${e.equation_number})` : ""}
                    {typeof e.confidence === "number" ? ` · layout score ${e.confidence.toFixed(2)}` : ""}
                  </p>
                  <Tex latex={e.latex} display />
                  <pre className="mt-1 overflow-x-auto rounded bg-surface-2 px-2 py-1 font-mono text-xs text-ink-2">{e.latex}</pre>
                </div>
                <div className="min-w-0">
                  <p className="text-xs text-muted">Original crop</p>
                  {asset(e.source_asset) ? (
                    // eslint-disable-next-line @next/next/no-img-element -- API asset
                    <img src={asset(e.source_asset)} alt={`Original crop of equation block ${e.order}`} loading="lazy" className="mt-1 max-w-full rounded border border-line bg-white" />
                  ) : (
                    <p className="text-sm text-danger">Crop missing</p>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="txt-h" className="mt-10">
        <h2 id="txt-h" className="font-serif text-xl text-ink">
          Flagged text blocks
        </h2>
        {flaggedText.length === 0 ? <p className="mt-3 text-sm text-muted">No text block was flagged.</p> : null}
        <ul className="mt-4 space-y-4">
          {flaggedText.map((b) =>
              b.type === "text" ? (
                <li key={b.block_id} className="grid gap-3 rounded-[var(--radius-md)] border border-line bg-surface p-4 md:grid-cols-2">
                  <div>
                    <p className="text-xs text-muted">Block {b.order} · English source</p>
                    <MixedText text={b.source_text} lang="en" className="mt-1 block text-sm text-ink-2" />
                  </div>
                  <div>
                    <p className="text-xs text-muted">
                      Hindi · {b.translation_method ?? "—"}
                      {typeof b.confidence === "number" ? ` · mean OCR line score ${b.confidence.toFixed(2)} (model-reported, not accuracy)` : ""}
                    </p>
                    {b.translated_text ? <MixedText text={b.translated_text} lang="hi" className="hindi mt-1 block text-ink" /> : <p className="text-sm text-muted">—</p>}
                  </div>
                </li>
              ) : null,
            )}
        </ul>
      </section>

      <section aria-labelledby="m-h" className="mt-10 grid gap-10 md:grid-cols-2">
        <div>
          <h2 id="m-h" className="font-serif text-xl text-ink">
            Stage metrics
          </h2>
          {metrics.length ? (
            <table className="mt-3 w-full text-sm">
              <tbody className="divide-y divide-line">
                {metrics.map(([k, v]) => (
                  <tr key={k}>
                    <th scope="row" className="py-1.5 pr-4 text-left font-normal text-ink-2">
                      {METRIC_LABELS[k]}
                    </th>
                    <td className="py-1.5 text-right tabular-nums text-ink">{formatSeconds(v)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="mt-3 text-sm text-muted">No timings were recorded.</p>
          )}
          {(doc.metrics.timing_notes ?? []).length ? (
            <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-muted">
              {doc.metrics.timing_notes!.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          ) : null}
          {stages.length && r.provenance.live ? (
            <p className="mt-3 text-xs text-muted">
              Server stage timings: {stages.map((s) => `${s.name} ${formatSeconds(s.seconds)}`).join(" · ")}
            </p>
          ) : null}
        </div>
        <div>
          <h2 className="font-serif text-xl text-ink">Models</h2>
          <dl className="mt-3 space-y-1.5 text-sm">
            <Row k="Parser" v={`paddleocr ${String(mv.paddleocr ?? "—")} · paddle ${String(mv.paddle ?? "—")} · ${String(mv.device ?? "—")}`} />
            <Row k="Translation" v={`${String(tr.model ?? "—")} @ ${String(tr.revision ?? "—").slice(0, 10)}`} />
            <Row k="Placeholder style" v={String(tr.placeholder_style ?? "—")} />
            <Row k="Pipeline" v={`techdoc ${String(mv.techdoc ?? "—")} · schema ${doc.schema_version}`} />
            <Row k="Provenance" v={`${r.provenance.provider} — ${r.provenance.live ? "live" : "precomputed batch result"}`} />
          </dl>
        </div>
      </section>
    </Wrap>
  );
}

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-ink">{value}</dd>
    </div>
  );
}
function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="grid grid-cols-[9rem_1fr] gap-2">
      <dt className="text-muted">{k}</dt>
      <dd className="break-words text-ink">{v}</dd>
    </div>
  );
}
function Wrap({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-[1100px] px-4 py-8 sm:px-6">{children}</div>;
}
