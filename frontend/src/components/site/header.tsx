import Link from "next/link";
import { ThemeToggle } from "./theme-toggle";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-paper/90 backdrop-blur supports-[backdrop-filter]:bg-paper/75">
      <div className="mx-auto flex h-14 max-w-[1440px] items-center gap-6 px-4 sm:px-6">
        <Link href="/" className="flex items-baseline gap-2 rounded-sm">
          <span className="font-serif text-lg font-semibold tracking-tight text-ink">techdoc</span>
          <span className="hidden font-hindi text-sm text-muted sm:inline" lang="hi">
            तकनीकी दस्तावेज़
          </span>
        </Link>
        <nav aria-label="Main" className="flex items-center gap-1 text-sm">
          <Link className="rounded-[var(--radius-sm)] px-3 py-2 text-ink-2 hover:bg-surface-2 hover:text-ink" href="/upload">
            Upload
          </Link>
          <Link className="rounded-[var(--radius-sm)] px-3 py-2 text-ink-2 hover:bg-surface-2 hover:text-ink" href="/recent">
            Recent
          </Link>
        </nav>
        <div className="ml-auto">
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
