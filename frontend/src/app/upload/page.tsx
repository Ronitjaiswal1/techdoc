"use client";

import { useMutation } from "@tanstack/react-query";
import { ArrowRight, Loader2, RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ServerMode } from "@/components/site/server-mode";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { DocumentPreview } from "@/components/upload/document-preview";
import { DocumentUploader } from "@/components/upload/document-uploader";
import { ACCEPTED_TYPES, api, ApiError, precheckFile } from "@/lib/api";
import { addRecent } from "@/lib/recent";
import { SAMPLES, sampleAsFile } from "@/lib/samples";

export default function UploadPage() {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const replaceInput = useRef<HTMLInputElement>(null);

  const upload = useMutation({
    mutationFn: (f: File) => api.upload(f),
    onSuccess: (r, f) => {
      addRecent({ id: r.task_id, filename: f.name, createdAt: new Date().toISOString() });
      router.push(`/tasks/${r.task_id}`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Upload failed."),
  });

  const choose = (f: File) => {
    setError(null);
    upload.reset();
    setFile(f);
  };

  return (
    <div className="mx-auto max-w-[1200px] px-4 py-10 sm:px-6">
      <h1 className="font-serif text-3xl text-ink">Upload a page</h1>
      <p className="mt-2 max-w-[65ch] text-ink-2">
        Choose an image of one printed English page. Results are private to whoever holds the task link; uploads are deleted
        automatically after the retention period.
      </p>
      <ServerMode className="mt-4" />

      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <section aria-label="Selected page" className="space-y-4">
          {file ? (
            <>
              <DocumentPreview file={file} />
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant="primary"
                  size="lg"
                  disabled={upload.isPending}
                  onClick={() => upload.mutate(file)}
                  data-testid="start-translation"
                >
                  {upload.isPending ? <Loader2 className="animate-spin" /> : <ArrowRight />}
                  {upload.isPending ? "Uploading…" : "Start translation"}
                </Button>
                <Button variant="secondary" size="lg" onClick={() => replaceInput.current?.click()}>
                  <RefreshCw /> Replace image
                </Button>
                <input
                  ref={replaceInput}
                  type="file"
                  accept={ACCEPTED_TYPES.join(",")}
                  className="sr-only"
                  tabIndex={-1}
                  aria-label="Replacement page image"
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
            </>
          ) : (
            <DocumentUploader onFile={choose} onError={setError} />
          )}
          {error ? (
            <Notice tone="danger" role="alert" title="This file can’t be used">
              <span data-testid="upload-error">{error}</span>
            </Notice>
          ) : null}
        </section>

        <aside aria-labelledby="samples-h" className="space-y-3">
          <h2 id="samples-h" className="font-medium text-ink">
            Or try a sample page
          </h2>
          <p className="text-sm text-muted">
            These pages were processed by the verified batch run, so they also work in demo mode.
          </p>
          <ul className="divide-y divide-line overflow-hidden rounded-[var(--radius-md)] border border-line bg-surface">
            {SAMPLES.map((s) => (
              <li key={s.file}>
                <button
                  type="button"
                  className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-surface-2"
                  onClick={async () => {
                    try {
                      choose(await sampleAsFile(s));
                    } catch (e) {
                      setError(e instanceof Error ? e.message : "Could not load sample.");
                    }
                  }}
                  data-testid={`sample-${s.file}`}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-ink">{s.title}</span>
                    <span className="block text-xs text-muted">{s.kind}</span>
                  </span>
                  {s.attribution ? (
                    <span className="shrink-0 text-xs text-muted">{s.attribution.text}</span>
                  ) : null}
                </button>
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted">
            arXiv pages are reproduced unmodified under{" "}
            <a className="underline" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">
              CC BY 4.0
            </a>
            ; see <a className="underline" href="/samples/ATTRIBUTION.md">attribution</a>.
          </p>
        </aside>
      </div>
    </div>
  );
}
