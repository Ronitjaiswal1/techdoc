"use client";

import { FileArchive, FileCode2, FileJson, FileText } from "lucide-react";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { api } from "@/lib/api";

export const FORMATS = [
  { f: "zip", Icon: FileArchive, title: "ZIP package", body: "Everything: result.json, Markdown, HTML, the original page, all crops and provenance." },
  { f: "html", Icon: FileCode2, title: "HTML", body: "Readable page with KaTeX math. Open it from the ZIP to see figures (they are separate files)." },
  { f: "md", Icon: FileText, title: "Markdown", body: "Hindi text with $…$ / $$…$$ math; figures referenced by relative path." },
  { f: "json", Icon: FileJson, title: "JSON", body: "The structured result (schema 1.2): blocks, bounding boxes, LaTeX, warnings, metrics." },
] as const;

export function ExportList({ id }: { id: string }) {
  return (
    <ul className="divide-y divide-line overflow-hidden rounded-[var(--radius-md)] border border-line">
      {FORMATS.map(({ f, Icon, title, body }) => (
        <li key={f}>
          <a
            href={api.downloadUrl(id, f)}
            download
            className="flex items-start gap-3 px-4 py-3 hover:bg-surface-2"
            data-testid={`download-${f}`}
          >
            <Icon aria-hidden className="mt-0.5 size-5 shrink-0 text-accent" />
            <span>
              <span className="block font-medium text-ink">{title}</span>
              <span className="block text-sm text-muted">{body}</span>
            </span>
          </a>
        </li>
      ))}
    </ul>
  );
}

export function ExportDialog({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <Dialog>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent title="Export" description="Download the result. PDF export is not offered until Devanagari shaping and equations are verified in PDF output.">
        <ExportList id={id} />
      </DialogContent>
    </Dialog>
  );
}
