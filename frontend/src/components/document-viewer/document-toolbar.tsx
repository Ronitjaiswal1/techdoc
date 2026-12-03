"use client";

import { ClipboardCheck, Columns2, Download, Eye, EyeOff, Languages } from "lucide-react";
import Link from "next/link";
import { ExportDialog } from "@/components/exports/export-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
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
}: {
  id: string;
  result: ResultResponse;
  mode: ViewMode;
  onMode: (m: ViewMode) => void;
  overlay: boolean;
  onOverlay: (v: boolean) => void;
  panel: "original" | "translation";
  onPanel: (p: "original" | "translation") => void;
}) {
  const warnings =
    (result.document.warnings ?? []).length + result.document.blocks.reduce((n, b) => n + (b.warnings ?? []).length, 0);
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface px-4 py-2 sm:px-6">
      <div className="mr-auto flex min-w-0 items-center gap-3">
        <h1 className="truncate font-serif text-lg text-ink" title={result.task.filename ?? undefined}>
          {result.task.filename ?? "Document"}
        </h1>
        <Badge tone={result.document.status === "completed" ? "ok" : result.document.status === "partial" ? "warn" : "danger"} data-testid="doc-status">
          {result.document.status === "completed" ? "Complete" : result.document.status === "partial" ? "Partial — review warnings" : "Failed"}
        </Badge>
      </div>

      {/* Mobile: switch panels; desktop shows both side by side */}
      <Tabs value={panel} onValueChange={(v) => onPanel(v as "original" | "translation")} className="lg:hidden">
        <TabsList aria-label="Panel">
          <TabsTrigger value="original">Original</TabsTrigger>
          <TabsTrigger value="translation">Hindi</TabsTrigger>
        </TabsList>
      </Tabs>

      <Tabs value={mode} onValueChange={(v) => onMode(v as ViewMode)}>
        <TabsList aria-label="Text view">
          <TabsTrigger value="hindi" data-testid="mode-hindi">
            <Languages /> Hindi
          </TabsTrigger>
          <TabsTrigger value="bilingual" data-testid="mode-bilingual">
            <Columns2 /> Bilingual
          </TabsTrigger>
        </TabsList>
      </Tabs>

      <Button
        variant="ghost"
        size="sm"
        aria-pressed={overlay}
        onClick={() => onOverlay(!overlay)}
        data-testid="toggle-overlay"
      >
        {overlay ? <Eye /> : <EyeOff />} Regions
      </Button>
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
