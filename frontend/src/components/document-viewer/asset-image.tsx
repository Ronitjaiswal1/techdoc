"use client";

import { ImageOff } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/utils";

/** <img> for an API asset that degrades to a visible notice when the file cannot be loaded
 *  (deleted, retention-expired or never produced), instead of a broken-image icon. */
export function AssetImage({
  src,
  alt,
  className,
  fallbackClassName,
}: {
  src?: string;
  alt: string;
  className?: string;
  fallbackClassName?: string;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  if (!src || failed === src) {
    return (
      <div
        role="img"
        aria-label={`${alt} — image not available`}
        data-asset-missing
        className={cn(
          "flex min-h-24 flex-col items-center justify-center gap-1 rounded border border-dashed border-line-strong p-4 text-center text-sm text-muted",
          fallbackClassName,
        )}
      >
        <ImageOff aria-hidden className="size-5" />
        Image not available{src ? " (the file could not be loaded)" : ""}
      </div>
    );
  }
  // eslint-disable-next-line @next/next/no-img-element -- API asset, not optimisable by next/image
  return <img src={src} alt={alt} loading="lazy" className={className} onError={() => setFailed(src)} />;
}
