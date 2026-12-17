"use client";

import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useState } from "react";
import { PageCompare } from "@/components/compare/page-compare";
import { DocumentToolbar } from "@/components/document-viewer/document-toolbar";
import { OriginalDocumentViewer } from "@/components/document-viewer/original-document-viewer";
import { ProvenanceBanner } from "@/components/document-viewer/provenance-banner";
import { TranslatedDocumentViewer } from "@/components/document-viewer/translated-document-viewer";
import type { ViewMode } from "@/components/document-viewer/blocks";
import { Notice } from "@/components/ui/notice";
import { hasResult, useTaskResult, useTaskStatus } from "@/hooks/use-task";
import type { Block } from "@/lib/api";
import { modeOf } from "@/lib/mode";
import { cn } from "@/lib/utils";

export default function DocumentPage() {
  const { id } = useParams<{ id: string }>();
  const status = useTaskStatus(id);
  const ready = hasResult(status.data);
  const result = useTaskResult(id, ready);
  const [selected, setSelected] = useState<string | null>(null);
  const [mode, setMode] = useState<ViewMode>("hindi");
  const [overlay, setOverlay] = useState(true);
  const [panel, setPanel] = useState<"original" | "translation">("translation");

  const select = useCallback((bid: string) => setSelected((cur) => (cur === bid ? cur : bid)), []);

  if (status.isError || result.isError) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10">
        <Notice tone="danger" role="alert" title="Could not load this document">
          {(status.error ?? result.error)?.message}
        </Notice>
      </div>
    );
  }
  if (status.data && !ready) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10">
        <Notice title="No result to show yet">
          This task is <strong>{status.data.status}</strong>. <Link href={`/tasks/${id}`}>See its progress</Link>.
        </Notice>
      </div>
    );
  }
  if (!result.data) {
    return (
      <p role="status" className="mx-auto flex max-w-3xl items-center gap-2 px-4 py-10 text-muted">
        <Loader2 className="size-4 animate-spin" /> Loading document…
      </p>
    );
  }

  const r = result.data;
  const doc = r.document;
  const assetUrl = (rel?: string | null) => (rel ? r.asset_urls[rel] : undefined);
  const original = assetUrl(doc.source_asset ?? "original.png");
  const docWarnings = doc.warnings ?? [];
  // A live result needs only a one-line note (in the toolbar); demo and batch results keep their full banner.
  const live = modeOf(r.provenance.mode, r.provenance.live) === "live";

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] flex-col">
      <DocumentToolbar
        id={id}
        result={r}
        mode={mode}
        onMode={setMode}
        overlay={overlay}
        onOverlay={setOverlay}
        panel={panel}
        onPanel={setPanel}
        subtitle={live ? <ProvenanceBanner provenance={r.provenance} /> : null}
      />
      {!live || docWarnings.length ? (
        <div className="space-y-2 px-4 pt-2 sm:px-6">
          {live ? null : <ProvenanceBanner provenance={r.provenance} />}
          {docWarnings.length ? (
            <details className="text-sm">
              <summary className="cursor-pointer text-warn">
                {docWarnings.length} page-level warning
                {docWarnings.length > 1 ? "s" : ""}
              </summary>
              <ul className="mt-1 list-disc space-y-0.5 pl-6 text-xs text-warn">
                {docWarnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : null}
      {mode === "layout" ? (
        <div className="min-h-0 flex-1 overflow-auto">
          <PageCompare taskId={id} className="mx-auto max-w-[1400px] px-4 py-5 sm:px-6" />
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-2">
          <section
            aria-label="Original page"
            className={cn("min-h-0 border-line lg:block lg:border-r", panel === "original" ? "block" : "hidden")}
          >
            {original && doc.image_width && doc.image_height ? (
              <OriginalDocumentViewer
                src={original}
                width={doc.image_width}
                height={doc.image_height}
                blocks={doc.blocks as Block[]}
                selected={selected}
                overlay={overlay}
                onSelect={(bid) => {
                  select(bid);
                  setPanel("translation");
                }}
              />
            ) : (
              <Notice tone="warn" className="m-4">
                The original page image is not available for this result.
              </Notice>
            )}
          </section>
          <section aria-label="Hindi document" className={cn("min-h-0 lg:block", panel === "translation" ? "block" : "hidden")}>
            <TranslatedDocumentViewer doc={doc} mode={mode} selected={selected} onSelect={select} assetUrl={assetUrl} />
          </section>
        </div>
      )}
    </div>
  );
}
