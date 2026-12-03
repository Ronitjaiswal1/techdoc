import { ArrowRight, FileImage, Languages, ScanText, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { Tex, MixedText } from "@/components/math/tex";
import { ServerMode } from "@/components/site/server-mode";
import { Button } from "@/components/ui/button";

// Verbatim, unedited input/output from the verified Kaggle batch run (techdoc-03 v2, page syn_math_calculus,
// blocks b002/b003). Not a mock-up.
const SPECIMEN = {
  en: "A quadratic equation in the variable x has the general form $ax^{2}+bx+c=0$ ,where $a\\ne0$ . Its roots are given by the quadratic formula.",
  hi: "चर x में एक द्विघात समीकरण का सामान्य रूप $ax^{2}+bx+c=0$ होता है, जहाँ $a\\ne0$ होता है। इसकी जड़ें द्विघात सूत्र द्वारा दी गई हैं।",
  eq: "x=\\frac{-b\\pm\\sqrt{b^{2}-4ac}}{2a}",
  eqNo: "4.1",
};

const STEPS = [
  {
    icon: FileImage,
    title: "Upload one page",
    body: "A PNG, JPEG or WEBP image of a single printed page — textbook, paper or exam sheet.",
  },
  {
    icon: ScanText,
    title: "Layout, text and formulas",
    body: "PP-StructureV3 finds blocks in reading order, reads the English text and recognises equations as LaTeX.",
  },
  {
    icon: Languages,
    title: "Hindi, with math protected",
    body: "IndicTrans2 translates prose; equations, numbers, units, citations and variables are locked so the model cannot alter them.",
  },
  {
    icon: ShieldCheck,
    title: "Review against the original",
    body: "Every block links to its region on the page. Warnings flag what the checks could not confirm.",
  },
];

const LIMITS = [
  "Single-letter variables inside sentences are often read as plain letters, not math (3 of 10 on our synthetic test pages).",
  "Hindi fluency and adequacy have not been measured by human reviewers yet; meaning errors in ordinary words occur.",
  "Text inside figures is not translated, and tables are kept as images.",
  "Processing a dense page on CPU takes minutes, not seconds.",
];

export default function Home() {
  return (
    <div className="mx-auto max-w-[1200px] px-4 sm:px-6">
      <section className="grid gap-10 py-12 md:grid-cols-[1.05fr_1fr] md:items-center md:py-20">
        <div>
          <p className="text-sm font-medium uppercase tracking-[0.14em] text-accent">English → हिन्दी · technical documents</p>
          <h1 className="mt-4 font-serif text-4xl leading-[1.12] tracking-tight text-ink sm:text-5xl">
            Read technical pages in Hindi, with every equation intact.
          </h1>
          <p className="mt-5 max-w-[58ch] text-[17px] leading-relaxed text-ink-2">
            techdoc turns an image of an English textbook or paper page into a structured Hindi document. Prose is translated;
            equations stay as LaTeX; figures are kept from the original page; and each translated block points back to where it came
            from.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button asChild variant="primary" size="lg">
              <Link href="/upload">
                Upload a page <ArrowRight />
              </Link>
            </Button>
            <span className="text-sm text-muted">PNG · JPEG · WEBP, one page, up to 15 MB</span>
          </div>
          <ServerMode className="mt-6" />
        </div>

        <figure className="rounded-[var(--radius-lg)] border border-line bg-surface p-5 shadow-[var(--shadow-soft)] sm:p-6">
          <figcaption className="mb-4 flex items-center justify-between gap-2 text-xs text-muted">
            <span>Unedited output from a verified batch run</span>
            <span className="font-mono">syn_math_calculus · b002–b003</span>
          </figcaption>
          <div className="space-y-4">
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted">Source</p>
              <MixedText className="mt-1 block text-[15px] leading-relaxed text-ink-2" text={SPECIMEN.en} lang="en" />
            </div>
            <div className="border-t border-line pt-4">
              <p className="text-xs font-medium uppercase tracking-wider text-muted">Hindi</p>
              <MixedText className="hindi mt-1 block text-ink" text={SPECIMEN.hi} lang="hi" />
              <div className="mt-2 flex items-center gap-3">
                <Tex latex={SPECIMEN.eq} display className="flex-1" />
                <span className="font-serif text-ink-2">({SPECIMEN.eqNo})</span>
              </div>
            </div>
          </div>
          <p className="mt-4 border-t border-line pt-3 text-xs leading-relaxed text-muted">
            The math is byte-identical to the source. The prose is not perfect: “roots” became जड़ें (plant roots) where मूल is the
            mathematical term — the kind of slip the review screen is for.
          </p>
        </figure>
      </section>

      <section aria-labelledby="how" className="border-t border-line py-14">
        <h2 id="how" className="font-serif text-2xl text-ink">
          How it works
        </h2>
        <ol className="mt-8 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s, i) => (
            <li key={s.title} className="relative">
              <div className="flex items-center gap-3">
                <span className="font-serif text-2xl text-accent">{i + 1}</span>
                <s.icon aria-hidden className="size-5 text-muted" />
              </div>
              <h3 className="mt-3 font-medium text-ink">{s.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-2">{s.body}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="scope" className="grid gap-10 border-t border-line py-14 md:grid-cols-2">
        <div>
          <h2 id="scope" className="font-serif text-2xl text-ink">
            What you get
          </h2>
          <ul className="mt-5 space-y-3 text-[15px] text-ink-2">
            <li>Hindi text in Devanagari, block by block, in reading order — with the English source beside it.</li>
            <li>Equations as LaTeX, rendered with KaTeX and copyable.</li>
            <li>Figures, graphs and tables cropped from the original page.</li>
            <li>Warnings wherever a check failed or the recognition was uncertain.</li>
            <li>Downloads: JSON, Markdown, HTML, or a ZIP with all assets.</li>
          </ul>
        </div>
        <div>
          <h2 className="font-serif text-2xl text-ink">Known limits</h2>
          <ul className="mt-5 space-y-3 text-[15px] text-ink-2">
            {LIMITS.map((l) => (
              <li key={l} className="border-l-2 border-warn-line pl-3">
                {l}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <footer className="border-t border-line py-8 text-xs text-muted">
        Models: PaddleOCR PP-StructureV3 (layout, OCR, PP-FormulaNet) and AI4Bharat IndicTrans2 en→indic (distilled 200M).
        Translations are machine-generated and need review before use.
      </footer>
    </div>
  );
}
