"use client";

import { ClipboardCheck, Columns2, Download, Eye, EyeOff, FileText, Languages } from "lucide-react";
import Link from "next/link";
import { ExportDialog } from "@/components/exports/export-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import type { ResultResponse } from "@/lib/api";
import type { ViewMode } from "./blocks";

export function DocumentToolbar({
  id,
  result,
  mode,
  onMode,
  overlay,
  onOverlay,
  panel,
  onPanel,
  subtitle,
}: {
  id: string;
  result: ResultResponse;
  mode: ViewMode;
  onMode: (m: ViewMode) => void;
  overlay: boolean;
  onOverlay: (v: boolean) => void;
  panel: "original" | "translation";
  onPanel: (p: "original" | "translation") => void;
  /** small line under the title (where the result came from, when it is live) */
  subtitle?: React.ReactNode;
}) {
  const warnings =
    (result.document.warnings ?? []).length + result.document.blocks.reduce((n, b) => n + (b.warnings ?? []).length, 0);
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface px-4 py-2 sm:px-6">
      <div className="mr-auto min-w-0 py-0.5">
        <div className="flex min-w-0 items-center gap-3">
          <h1 className="truncate font-serif text-lg leading-tight text-ink" title={result.task.filename ?? undefined}>
            {result.task.filename ?? "Document"}
          </h1>
          <Badge
            tone={result.document.status === "completed" ? "ok" : result.document.status === "partial" ? "warn" : "danger"}
            data-testid="doc-status"
          >
            {result.document.status === "completed"
              ? "Complete"
              : result.document.status === "partial"
                ? "Partial — review warnings"
                : "Failed"}
          </Badge>
        </div>
        {subtitle ? <div className="mt-0.5">{subtitle}</div> : null}
      </div>

      {/* Mobile: switch panels; desktop shows both side by side */}
      <Segmented
        label="Panel"
        className={mode === "layout" ? "hidden" : "lg:hidden"}
        value={panel}
        onChange={onPanel}
        options={[
          { value: "original", label: "Original" },
          { value: "translation", label: "Hindi" },
        ]}
      />
      <Segmented
        label="Text view"
        value={mode}
        onChange={onMode}
        options={[
          {
            value: "hindi",
            label: (
              <>
                <Languages /> Hindi
              </>
            ),
            testId: "mode-hindi",
          },
          {
            value: "bilingual",
            label: (
              <>
                <Columns2 /> Bilingual
              </>
            ),
            testId: "mode-bilingual",
          },
          {
            value: "layout",
            label: (
              <>
                <FileText /> Page
              </>
            ),
            testId: "mode-layout",
          },
        ]}
      />

      {mode === "layout" ? null : (
        <Button variant="ghost" size="sm" aria-pressed={overlay} onClick={() => onOverlay(!overlay)} data-testid="toggle-overlay">
          {overlay ? <Eye /> : <EyeOff />} Regions
        </Button>
      )}
      <Button asChild variant="ghost" size="sm">
        <Link href={`/documents/${id}/review`}>
          <ClipboardCheck /> Review{warnings ? ` (${warnings})` : ""}
        </Link>
      </Button>
      <ExportDialog id={id}>
        <Button variant="primary" size="sm" data-testid="open-export">
          <Download /> Export
        </Button>
      </ExportDialog>
    </div>
  );
}
