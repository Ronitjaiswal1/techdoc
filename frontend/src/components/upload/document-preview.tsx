"use client";

import { FileText } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { isPdf } from "@/lib/api";
import { formatBytes } from "@/lib/utils";

function Meta({ file, extra }: { file: File; extra?: React.ReactNode }) {
  return (
    <figcaption className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
      <span className="min-w-0 truncate font-medium text-ink" data-testid="file-name">
        {file.name}
      </span>
      <span className="text-muted">
        {formatBytes(file.size)}
        {extra}
      </span>
    </figcaption>
  );
}

/** A chosen PDF: no page rendering in the browser, just what will happen to it. */
function PdfCard({ file }: { file: File }) {
  return (
    <figure className="flex items-start gap-4 rounded-[var(--radius-md)] border border-line bg-paper/60 p-4">
      <span aria-hidden className="grid size-12 shrink-0 place-items-center rounded-[var(--radius-sm)] bg-accent-soft text-accent">
        <FileText className="size-6" />
      </span>
      <div className="min-w-0 space-y-1">
        <Meta file={file} extra=" · PDF" />
        <p className="text-[13px] leading-relaxed text-muted">
          Every page is translated, then you download one Hindi PDF with the same layout. About a minute per page.
        </p>
      </div>
    </figure>
  );
}

/** Local preview of the chosen file (object URL set on the <img>, revoked on change/unmount). */
export function DocumentPreview({ file }: { file: File }) {
  return isPdf(file) ? <PdfCard file={file} /> : <ImagePreview file={file} />;
}

function ImagePreview({ file }: { file: File }) {
  const img = useRef<HTMLImageElement>(null);
  const [dims, setDims] = useState<{ file: File; w: number; h: number } | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    if (img.current) img.current.src = u;
    return () => URL.revokeObjectURL(u);
  }, [file]);
  const size = dims && dims.file === file ? dims : null;
  return (
    <figure className="space-y-3">
      <div className="grid h-[min(46vh,380px)] place-items-center overflow-hidden rounded-[var(--radius-md)] border border-line bg-surface-2 p-3">
        {/* eslint-disable-next-line @next/next/no-img-element -- local blob preview, not optimisable */}
        <img
          ref={img}
          alt={`Preview of ${file.name}`}
          className="max-h-full w-auto max-w-full bg-white shadow-[var(--shadow-soft)]"
          onLoad={(e) => setDims({ file, w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
        />
      </div>
      <Meta
        file={file}
        extra={
          <>
            {" · "}
            {file.type.replace("image/", "").toUpperCase()}
            {size ? ` · ${size.w} × ${size.h} px` : null}
          </>
        }
      />
    </figure>
  );
}
