"use client";

import katex from "katex";
import { memo, useMemo } from "react";
import { splitInlineMath } from "@/lib/inline-math";
import { cn } from "@/lib/utils";

/** Renders LaTeX with KaTeX. trust:false (no \href/\includegraphics etc. from OCR'd input) and
 *  maxExpand bounds macro expansion and maxSize (em) bounds \rule/\kern boxes. Unparseable input is shown verbatim and marked, never dropped. */
export const Tex = memo(function Tex({ latex, display = false, className }: { latex: string; display?: boolean; className?: string }) {
  const html = useMemo(() => {
    try {
      return {
        ok: true as const,
        html: katex.renderToString(latex, { displayMode: display, throwOnError: true, trust: false, strict: "ignore", maxExpand: 500, maxSize: 20, output: "htmlAndMathml" }),
      };
    } catch (e) {
      return { ok: false as const, error: e instanceof Error ? e.message : String(e) };
    }
  }, [latex, display]);
  if (!html.ok) {
    return (
      <code className={cn("math-error", className)} title={`KaTeX could not render this: ${html.error}`} data-math-error="1">
        {display ? `$$${latex}$$` : `$${latex}$`}
      </code>
    );
  }
  return display ? (
    <div className={cn("math-display", className)} data-math="display" dangerouslySetInnerHTML={{ __html: html.html }} />
  ) : (
    <span className={className} data-math="inline" dangerouslySetInnerHTML={{ __html: html.html }} />
  );
});

/** Mixed prose + inline math (Hindi or English). */
export function MixedText({ text, className, lang }: { text: string; className?: string; lang?: string }) {
  const parts = useMemo(() => splitInlineMath(text), [text]);
  return (
    <span className={className} lang={lang}>
      {parts.map((p, i) => (p.kind === "text" ? <span key={i}>{p.value}</span> : <Tex key={i} latex={p.value} display={p.display} />))}
    </span>
  );
}
