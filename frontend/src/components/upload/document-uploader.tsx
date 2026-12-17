"use client";

import { Upload } from "lucide-react";
import { useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { ACCEPTED_TYPES, MAX_PDF_MB, MAX_PDF_PAGES, MAX_UPLOAD_MB, precheckFile } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Drag-and-drop + file picker. Reports a validated File or an error message. */
export function DocumentUploader({ onFile, onError }: { onFile: (f: File) => void; onError: (msg: string) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const hintId = useId();
  const [over, setOver] = useState(false);

  function accept(files: FileList | null) {
    if (!files || files.length === 0) return;
    if (files.length > 1) {
      onError("Please choose one file at a time: a PDF or one page image.");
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
      // the whole zone opens the picker on click; the button inside is the keyboard/screen-reader control
      onClick={(e) => {
        if (e.target === e.currentTarget) input.current?.click();
      }}
      className={cn(
        "flex cursor-pointer flex-col items-center justify-center gap-4 rounded-[var(--radius-md)] border-2 border-dashed px-6 py-10 text-center transition-colors duration-150 sm:py-12",
        over ? "border-accent bg-accent-soft" : "border-line-strong bg-paper/60 hover:border-accent/60 hover:bg-accent-soft/40",
      )}
      data-testid="dropzone"
    >
      <span aria-hidden className="pointer-events-none grid size-12 place-items-center rounded-full bg-accent-soft text-accent">
        <Upload className="size-5" />
      </span>
      <div className="pointer-events-none space-y-1">
        <p className="text-[17px] font-medium text-ink">Drop a PDF or a page image</p>
        <p id={hintId} className="text-[13px] text-muted">
          PDF up to {MAX_PDF_PAGES} pages ({MAX_PDF_MB} MB) · PNG, JPEG or WEBP up to {MAX_UPLOAD_MB} MB
        </p>
      </div>
      <Button type="button" variant="secondary" onClick={() => input.current?.click()} aria-describedby={hintId}>
        Choose file
      </Button>
      <input
        ref={input}
        type="file"
        accept={ACCEPTED_TYPES.join(",")}
        className="sr-only"
        tabIndex={-1}
        aria-label="PDF or page image file"
        data-testid="file-input"
        onChange={(e) => {
          accept(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}
