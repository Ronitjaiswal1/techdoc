import { Check } from "lucide-react";
import { Tex, MixedText } from "@/components/math/tex";
import { TranslatePanel } from "@/components/upload/translate-panel";

// Verbatim, unedited input/output from the verified Kaggle batch run (techdoc-03 v2, page syn_math_calculus,
// blocks b002/b003). Not a mock-up.
const SPECIMEN = {
  en: "A quadratic equation in the variable x has the general form $ax^{2}+bx+c=0$ ,where $a\\ne0$ . Its roots are given by the quadratic formula.",
  hi: "चर x में एक द्विघात समीकरण का सामान्य रूप $ax^{2}+bx+c=0$ होता है, जहाँ $a\\ne0$ होता है। इसकी जड़ें द्विघात सूत्र द्वारा दी गई हैं।",
  eq: "x=\\frac{-b\\pm\\sqrt{b^{2}-4ac}}{2a}",
  eqNo: "4.1",
};

const FACTS = [
  "Download a Hindi PDF with the same pages and layout",
  "Equations stay as LaTeX: they are never translated",
  "Every Hindi paragraph links back to its place on the page",
];

const LIMITS = [
  "Single-letter variables inside sentences are sometimes read as plain letters, not math (3 of 10 on our synthetic test pages).",
  "Hindi quality has not yet been rated by human reviewers; ordinary words can be mistranslated.",
  "Text inside figures is not translated, and tables are kept as images.",
  "Low-quality scans lose word spacing in OCR; text-based PDFs work best.",
];

export default function Home() {
  return (
    <div className="container-page">
      <section className="grid gap-8 pb-16 pt-8 sm:gap-10 sm:pt-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-16 lg:pb-20">
        <div className="lg:self-center">
          <p className="text-eyebrow text-accent">
            English → <span lang="hi" className="font-hindi normal-case tracking-normal">हिन्दी</span> · technical documents
          </p>
          <h1 className="text-display mt-4 text-ink">Technical documents in Hindi, with every equation intact.</h1>
          <p className="mt-5 max-w-[46ch] text-[17px] leading-relaxed text-ink-2">
            Upload an English paper, textbook page or exam sheet. Read it in Hindi, with formulas and figures exactly as they were.
          </p>
          <ul className="mt-8 hidden space-y-3 sm:block">
            {FACTS.map((f) => (
              <li key={f} className="flex items-start gap-3 text-[15px] text-ink-2">
                <span aria-hidden className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-ok-bg text-ok">
                  <Check className="size-3.5" strokeWidth={2.5} />
                </span>
                {f}
              </li>
            ))}
          </ul>
        </div>
        <TranslatePanel />
      </section>

      <section aria-labelledby="example-h" className="grid gap-8 border-t border-line py-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-16">
        <div>
          <h2 id="example-h" className="text-title text-ink">
            What the output looks like
          </h2>
          <p className="mt-3 max-w-[46ch] text-ink-2">
            Unedited output from a verified run. The math is byte-identical to the source; the prose is good but not perfect. Here
            “roots” became <span lang="hi" className="font-hindi">जड़ें</span> (plant roots) where{" "}
            <span lang="hi" className="font-hindi">मूल</span> is the mathematical term, which is what the review screen is for.
          </p>
        </div>
        <figure className="overflow-hidden rounded-[var(--radius-lg)] border border-line bg-surface">
          <div className="grid divide-y divide-line sm:grid-cols-2 sm:divide-x sm:divide-y-0">
            <div className="p-5">
              <p className="text-eyebrow text-muted">English</p>
              <MixedText className="mt-2 block text-[15px] leading-relaxed text-ink-2" text={SPECIMEN.en} lang="en" />
            </div>
            <div className="p-5">
              <p className="text-eyebrow text-accent">Hindi</p>
              <MixedText className="hindi mt-2 block text-ink" text={SPECIMEN.hi} lang="hi" />
            </div>
          </div>
          <div className="flex items-center gap-3 border-t border-line bg-paper/50 px-5 py-3">
            <Tex latex={SPECIMEN.eq} display className="flex-1" />
            <span className="font-serif text-ink-2">({SPECIMEN.eqNo})</span>
          </div>
          <figcaption className="sr-only">Sample page syn_math_calculus, blocks b002–b003</figcaption>
        </figure>
      </section>

      <section aria-label="Limitations" className="border-t border-line py-10">
        <details className="group max-w-[75ch]">
          <summary className="flex cursor-pointer list-none items-center gap-2 text-[15px] font-medium text-ink [&::-webkit-details-marker]:hidden">
            <span aria-hidden className="text-muted transition-transform duration-150 group-open:rotate-90">
              ›
            </span>
            Known limitations
          </summary>
          <ul className="mt-4 space-y-2 pl-5 text-[15px] text-ink-2">
            {LIMITS.map((l) => (
              <li key={l} className="list-disc marker:text-warn-line">
                {l}
              </li>
            ))}
          </ul>
        </details>
      </section>

      <footer className="flex flex-wrap justify-between gap-x-6 gap-y-2 border-t border-line py-6 text-xs text-muted">
        <span>Models: PaddleOCR PP-StructureV3 (layout, OCR, formulas) · AI4Bharat IndicTrans2 en→indic (200M).</span>
        <span>Machine translation: review before use.</span>
      </footer>
    </div>
  );
}
