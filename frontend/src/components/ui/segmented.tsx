"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

/** A group of mutually exclusive toggle buttons (view switches). Not tabs: there are no tab panels,
 *  so each option is a button with aria-pressed inside a labelled group. */
export function Segmented<T extends string>({
  label,
  value,
  onChange,
  options,
  className,
}: {
  label: string;
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: React.ReactNode; testId?: string }[];
  className?: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn("inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-line bg-surface-2 p-1", className)}
    >
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={on}
            data-state={on ? "active" : "inactive"}
            data-testid={o.testId}
            onClick={() => onChange(o.value)}
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-[5px] px-3 text-sm text-muted transition-colors hover:text-ink [&_svg]:size-4",
              on && "bg-surface text-ink shadow-[var(--shadow-soft)]",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
