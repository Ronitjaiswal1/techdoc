"use client";

import { FileImage, UploadCloud } from "lucide-react";
import { useId, useRef, useState } from "react";
import { ACCEPTED_TYPES, MAX_UPLOAD_MB, precheckFile } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Drag-and-drop + file picker. Reports a validated File or an error message. */
export function DocumentUploader({
  onFile,
  onError,
  compact = false,
}: {
  onFile: (f: File) => void;
  onError: (msg: string) => void;
  compact?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const hintId = useId();
  const [over, setOver] = useState(false);

  function accept(files: FileList | null) {
    if (!files || files.length === 0) return;
    if (files.length > 1) {
      onError("Please choose one page image at a time.");
      return;
    }
    const f = files[0]!;
    const err = precheckFile(f);
    if (err) onError(err);
    else onFile(f);
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        accept(e.dataTransfer.files);
      }}
      className={cn(
        "flex flex-col items-center justify-center rounded-[var(--radius-lg)] border-2 border-dashed text-center transition-colors",
        compact ? "gap-2 px-4 py-6" : "gap-3 px-6 py-14",
        over ? "border-accent bg-accent-soft" : "border-line-strong bg-surface hover:bg-surface-2/60",
      )}
      data-testid="dropzone"
    >
      {compact ? <FileImage aria-hidden className="size-6 text-muted" /> : <UploadCloud aria-hidden className="size-9 text-muted" />}
      <div>
        <button
          type="button"
          onClick={() => input.current?.click()}
          className="font-medium text-accent underline-offset-4 hover:underline"
          aria-describedby={hintId}
        >
          Choose an image
        </button>{" "}
        <span className="text-ink-2">or drop it here</span>
      </div>
      <p id={hintId} className="text-xs text-muted">
        One page · PNG, JPEG or WEBP · up to {MAX_UPLOAD_MB} MB · shorter side at least 200 px
      </p>
      <input
        ref={input}
        type="file"
        accept={ACCEPTED_TYPES.join(",")}
        className="sr-only"
        tabIndex={-1}
        aria-label="Page image file"
        data-testid="file-input"
        onChange={(e) => {
          accept(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}
