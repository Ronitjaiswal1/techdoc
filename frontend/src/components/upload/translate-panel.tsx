"use client";

import { useMutation } from "@tanstack/react-query";
import { ArrowRight, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { useServerMode } from "@/components/site/server-mode";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { ACCEPTED_TYPES, api, ApiError, isPdf, precheckFile } from "@/lib/api";
import { addRecent } from "@/lib/recent";
import { SAMPLES, sampleAsFile, sampleThumb, type Sample } from "@/lib/samples";
import { cn } from "@/lib/utils";
import { DocumentPreview } from "./document-preview";
import { DocumentUploader } from "./document-uploader";

const STATUS: Record<ReturnType<typeof useServerMode>["kind"], string> = {
  checking: "Checking the processing server…",
  live: "Runs live on a GPU · about a minute per page",
  batch: "Batch mode · new pages are queued for an offline run",
  demo: "Demo mode · only the sample pages return results",
  none: "No model configured · uploads will not be processed",
  offline: "The processing server is not reachable",
};
const DOT: Record<ReturnType<typeof useServerMode>["kind"], string> = {
  checking: "bg-line-strong",
  live: "bg-ok",
  batch: "bg-accent",
  demo: "bg-warn-line",
  none: "bg-danger",
  offline: "bg-danger",
};

/** The one thing this app is for: choose a document (or a sample) and start the translation. */
export function TranslatePanel({ className }: { className?: string }) {
  const router = useRouter();
  const server = useServerMode();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [allSamples, setAllSamples] = useState(false);
  const [loadingSample, setLoadingSample] = useState<string | null>(null);
  const replaceInput = useRef<HTMLInputElement>(null);

  const upload = useMutation({
    mutationFn: async (f: File) =>
      isPdf(f) ? ({ kind: "pdf", r: await api.uploadPdf(f) } as const) : ({ kind: "image", r: await api.upload(f) } as const),
    onSuccess: (res, f) => {
      const createdAt = new Date().toISOString();
      if (res.kind === "pdf") {
        addRecent({ id: res.r.job_id, filename: f.name, createdAt, kind: "pdf" });
        router.push(`/pdf/${res.r.job_id}`);
        return;
      }
      addRecent({ id: res.r.task_id, filename: f.name, createdAt, kind: "page" });
      router.push(`/tasks/${res.r.task_id}`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Upload failed."),
  });

  const choose = (f: File) => {
    setError(null);
    upload.reset();
    setFile(f);
  };
  const pickSample = async (s: Sample) => {
    setLoadingSample(s.file);
    try {
      choose(await sampleAsFile(s));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the sample.");
    } finally {
      setLoadingSample(null);
    }
  };
  const samples = allSamples ? SAMPLES : SAMPLES.filter((s) => s.featured);

  return (
    <section
      aria-label="Translate a document"
      className={cn(
        "overflow-hidden rounded-[var(--radius-lg)] border border-line bg-surface shadow-[var(--shadow-soft)]",
        className,
      )}
    >
      <div className="space-y-4 p-4 sm:p-6">
        {file ? (
          <>
            <DocumentPreview file={file} />
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button
                variant="primary"
                size="lg"
                className="sm:flex-1"
                disabled={upload.isPending}
                onClick={() => upload.mutate(file)}
                data-testid="start-translation"
              >
                {upload.isPending ? <Loader2 className="animate-spin" /> : null}
                {upload.isPending ? "Uploading…" : "Translate to Hindi"}
                {upload.isPending ? null : <ArrowRight />}
              </Button>
              <Button variant="secondary" size="lg" disabled={upload.isPending} onClick={() => replaceInput.current?.click()}>
                Choose another file
              </Button>
              <input
                ref={replaceInput}
                type="file"
                accept={ACCEPTED_TYPES.join(",")}
                className="sr-only"
                tabIndex={-1}
                aria-label="Replacement file"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) {
                    const err = precheckFile(f);
                    if (err) setError(err);
                    else choose(f);
                  }
                  e.target.value = "";
                }}
              />
            </div>
            <button
              type="button"
              className="text-[13px] text-muted underline-offset-4 hover:text-ink hover:underline"
              onClick={() => {
                setFile(null);
                setError(null);
              }}
            >
              ← Back to samples
            </button>
          </>
        ) : (
          <DocumentUploader onFile={choose} onError={setError} />
        )}
        {error ? (
          <Notice tone="danger" role="alert" title="This file can’t be used">
            <span data-testid="upload-error">{error}</span>
          </Notice>
        ) : null}
      </div>

      {file ? null : (
        <div className="border-t border-line px-4 py-5 sm:px-6">
          <div className="flex items-baseline justify-between gap-4">
            <h2 className="text-sm font-medium text-ink">Or try a sample page</h2>
            <button
              type="button"
              className="text-[13px] font-medium text-accent underline-offset-4 hover:underline"
              aria-expanded={allSamples}
              onClick={() => setAllSamples((v) => !v)}
            >
              {allSamples ? "Show fewer" : `All ${SAMPLES.length} samples`}
            </button>
          </div>
          <ul className="mt-4 grid grid-cols-2 gap-x-3 gap-y-4 sm:grid-cols-4">
            {samples.map((s) => (
              <li key={s.file}>
                <button
                  type="button"
                  className="group block w-full rounded-[var(--radius-sm)] text-left"
                  onClick={() => pickSample(s)}
                  disabled={loadingSample !== null}
                  data-testid={`sample-${s.file}`}
                >
                  <span className="relative block aspect-[240/311] overflow-hidden rounded-[var(--radius-sm)] border border-line bg-white transition-[border-color,box-shadow] duration-150 group-hover:border-accent/60 group-hover:shadow-[var(--shadow-soft)]">
                    {/* eslint-disable-next-line @next/next/no-img-element -- static 4–12 KB thumbnails */}
                    <img
                      src={sampleThumb(s)}
                      alt=""
                      width={240}
                      height={311}
                      loading="lazy"
                      decoding="async"
                      className="size-full object-cover object-top transition-transform duration-200 group-hover:scale-[1.03]"
                    />
                    {loadingSample === s.file ? (
                      <span className="absolute inset-0 grid place-items-center bg-surface/70">
                        <Loader2 aria-hidden className="size-5 animate-spin text-accent" />
                      </span>
                    ) : null}
                  </span>
                  <span className="mt-2 line-clamp-2 block text-[13px] font-medium leading-snug text-ink group-hover:text-accent">
                    {s.title}
                  </span>
                  <span className="block text-xs text-muted">{s.kind}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs text-muted">
            arXiv pages are reproduced unmodified under{" "}
            <a className="underline underline-offset-2 hover:text-ink" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">
              CC BY 4.0
            </a>{" "}
            (<a className="underline underline-offset-2 hover:text-ink" href="/samples/ATTRIBUTION.md">attribution</a>).
          </p>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line bg-paper/50 px-4 py-3 text-xs text-muted sm:px-6">
        <span className="flex items-center gap-2" title={server.long}>
          <span aria-hidden className={cn("size-1.5 rounded-full", DOT[server.kind])} />
          {STATUS[server.kind]}
        </span>
        <span>Only people with the link can open a result.</span>
      </div>
    </section>
  );
}
