"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ExportList } from "@/components/exports/export-dialog";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { hasResult, useTaskStatus } from "@/hooks/use-task";

export default function ExportPage() {
  const { id } = useParams<{ id: string }>();
  const s = useTaskStatus(id);
  return (
    <div className="mx-auto max-w-[720px] px-4 py-8 sm:px-6">
      <Button asChild variant="link" size="sm">
        <Link href={`/documents/${id}`}>
          <ArrowLeft /> Back to the document
        </Link>
      </Button>
      <h1 className="mt-2 font-serif text-3xl text-ink">Export</h1>
      <p className="mt-1 text-ink-2">{s.data?.filename}</p>
      <div className="mt-6">
        {s.isError ? (
          <Notice tone="danger" role="alert">
            {s.error.message}
          </Notice>
        ) : s.data && !hasResult(s.data) ? (
          <Notice title="Nothing to export">This task has no result ({s.data.status}).</Notice>
        ) : (
          <ExportList id={id} />
        )}
      </div>
      <p className="mt-6 text-sm text-muted">
        PDF export is intentionally not offered yet: it will be added only after Devanagari shaping and equation rendering are
        verified in the generated PDF.
      </p>
    </div>
  );
}
