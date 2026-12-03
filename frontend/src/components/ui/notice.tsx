import { AlertTriangle, Info, OctagonAlert } from "lucide-react";
import * as React from "react";
import { cn } from "@/lib/utils";

const tones = {
  info: { cls: "border-line bg-surface-2 text-ink-2", Icon: Info },
  warn: { cls: "border-warn-line bg-warn-bg text-warn", Icon: AlertTriangle },
  danger: { cls: "border-danger/40 bg-danger-bg text-danger", Icon: OctagonAlert },
} as const;

export function Notice({
  tone = "info",
  title,
  children,
  className,
  role,
}: {
  tone?: keyof typeof tones;
  title?: string;
  children?: React.ReactNode;
  className?: string;
  role?: "alert" | "status";
}) {
  const { cls, Icon } = tones[tone];
  return (
    <div role={role} className={cn("flex gap-3 rounded-[var(--radius-md)] border px-4 py-3 text-sm", cls, className)}>
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 space-y-1">
        {title ? <p className="font-medium">{title}</p> : null}
        {children ? <div className="leading-relaxed [&_a]:underline">{children}</div> : null}
      </div>
    </div>
  );
}
