import { AlertTriangle } from "lucide-react";

/** One pipeline warning, verbatim (the text is produced by the checks; nothing is paraphrased away). */
export function QualityWarning({ text }: { text: string }) {
  return (
    <p className="flex items-start gap-2 rounded-[var(--radius-sm)] border-l-2 border-warn-line bg-warn-bg px-2.5 py-1.5 text-xs leading-relaxed text-warn" data-warning>
      <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span>{text}</span>
    </p>
  );
}

/** Groups warning strings into review categories (same buckets as notebook 04). */
export function warningCategory(w: string): string {
  const s = w.toLowerCase();
  if (s.includes("protected") || s.includes("number") || s.includes("symbol")) return "Math, numbers & symbols";
  if (s.includes("placeholder") || s.includes("span-wise")) return "Translation fallback";
  if (s.includes("terminology")) return "Terminology";
  if (s.includes("ocr") || s.includes("confidence")) return "Recognition confidence";
  if (s.includes("not covered") || s.includes("missing")) return "Possibly missing content";
  if (s.includes("order")) return "Reading order";
  if (s.includes("devanagari") || s.includes("untranslated") || s.includes("length") || s.includes("repeat")) return "Translation quality";
  if (s.includes("latex") || s.includes("brace")) return "Formula recognition";
  return "Other";
}
