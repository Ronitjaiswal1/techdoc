"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { ServerMode } from "./server-mode";
import { ThemeToggle } from "./theme-toggle";

const NAV = [
  { href: "/", label: "Translate", match: (p: string) => p === "/" || p === "/upload" },
  { href: "/recent", label: "History", match: (p: string) => p.startsWith("/recent") },
];

export function SiteHeader() {
  const path = usePathname() ?? "/";
  // The document workspace is full-bleed; elsewhere the header shares the page container's left edge.
  const wide = path.startsWith("/documents/") && !path.endsWith("/review") && !path.endsWith("/export");
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-paper/85 backdrop-blur supports-[backdrop-filter]:bg-paper/70">
      <div className={cn("flex h-14 items-center gap-4 sm:gap-8", wide ? "px-4 sm:px-6" : "container-page")}>
        <Link href="/" className="flex items-center gap-2.5 rounded-[var(--radius-sm)]">
          <span
            aria-hidden
            className="grid size-8 place-items-center rounded-[8px] bg-accent pb-0.5 font-hindi text-[18px] font-semibold leading-none text-accent-ink"
          >
            अ
          </span>
          <span className="flex flex-col leading-none">
            <span className="font-serif text-[17px] font-semibold tracking-tight text-ink">techdoc</span>
            <span className="mt-1 hidden text-[11px] text-muted sm:block">
              English → <span lang="hi" className="font-hindi">हिन्दी</span>
            </span>
          </span>
        </Link>
        <nav aria-label="Main" className="flex items-center gap-1 text-sm">
          {NAV.map((n) => {
            const on = n.match(path);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={on ? "page" : undefined}
                className={cn(
                  "relative rounded-[var(--radius-sm)] px-3 py-2 transition-colors",
                  on ? "font-medium text-ink" : "text-muted hover:bg-surface-2 hover:text-ink",
                )}
              >
                {n.label}
                {on ? <span aria-hidden className="absolute inset-x-3 -bottom-[11px] h-0.5 rounded-full bg-accent" /> : null}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <ServerMode className="hidden sm:inline-flex" />
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
