"use client";

import { useEffect, useRef, useState } from "react";
import { formatBytes } from "@/lib/utils";

/** Local preview of the chosen file (object URL set on the <img>, revoked on change/unmount). */
export function DocumentPreview({ file }: { file: File }) {
  const img = useRef<HTMLImageElement>(null);
  const [dims, setDims] = useState<{ file: File; w: number; h: number } | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    if (img.current) img.current.src = u;
    return () => URL.revokeObjectURL(u);
  }, [file]);
  const size = dims && dims.file === file ? dims : null;
  return (
    <figure className="overflow-hidden rounded-[var(--radius-md)] border border-line bg-surface">
      <div className="grid max-h-[62vh] place-items-center overflow-auto bg-surface-2 p-3">
        {/* eslint-disable-next-line @next/next/no-img-element -- local blob preview, not optimisable */}
        <img
          ref={img}
          alt={`Preview of ${file.name}`}
          className="max-h-[58vh] w-auto max-w-full border border-line bg-white shadow-[var(--shadow-soft)]"
          onLoad={(e) => setDims({ file, w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
        />
      </div>
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-4 py-3 text-sm">
        <span className="min-w-0 truncate font-medium text-ink" data-testid="file-name">
          {file.name}
        </span>
        <span className="text-muted">{formatBytes(file.size)}</span>
        <span className="text-muted">{file.type.replace("image/", "").toUpperCase()}</span>
        {size ? (
          <span className="text-muted">
            {size.w} × {size.h} px
          </span>
        ) : null}
      </figcaption>
    </figure>
  );
}
