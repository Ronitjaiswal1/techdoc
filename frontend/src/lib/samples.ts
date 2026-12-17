/** Sample pages served from /public/samples (byte-identical to the batch-run inputs). */
export type Sample = {
  file: string;
  title: string;
  kind: string;
  /** shown before "More samples" is opened */
  featured?: boolean;
  attribution?: { text: string; href: string };
};

const CC = "CC BY 4.0";
export const SAMPLES: Sample[] = [
  { file: "syn_math_calculus.png", title: "Quadratics and integrals", kind: "Textbook", featured: true },
  { file: "syn_physics_newton.png", title: "Newton's second law", kind: "Textbook", featured: true },
  {
    file: "arxiv_physics_2col_eq_p3.png",
    title: "Shaderous hydrodynamics, p. 3",
    kind: "arXiv · two columns",
    featured: true,
    attribution: { text: `arXiv:2611.31162 · ${CC}`, href: "https://arxiv.org/abs/2611.31162" },
  },
  {
    file: "arxiv_cs_rank_p5.png",
    title: "Coalitional rank manipulation, p. 5",
    kind: "arXiv · CS",
    featured: true,
    attribution: { text: `arXiv:2612.04355 · ${CC}`, href: "https://arxiv.org/abs/2612.04355" },
  },
  { file: "syn_cs_two_column.png", title: "Binary search (two columns)", kind: "Paper" },
  { file: "syn_exam_physics.png", title: "Physics exam sheet", kind: "Exam" },
  {
    file: "arxiv_math_bernoulli_p5.png",
    title: "Bernoulli energy, p. 5",
    kind: "arXiv · math",
    attribution: { text: `arXiv:2612.03754 · ${CC}`, href: "https://arxiv.org/abs/2612.03754" },
  },
  {
    file: "arxiv_physics_2col_fig_p5.png",
    title: "Shaderous hydrodynamics, p. 5",
    kind: "arXiv · figures",
    attribution: { text: `arXiv:2611.31162 · ${CC}`, href: "https://arxiv.org/abs/2611.31162" },
  },
];

/** Small WebP of the top of the page (public/samples/thumbs), a few KB each; the sample itself is unchanged. */
export const sampleThumb = (s: Sample) => `/samples/thumbs/${s.file.replace(/\.png$/, ".webp")}`;

export async function sampleAsFile(s: Sample): Promise<File> {
  const res = await fetch(`/samples/${s.file}`);
  if (!res.ok) throw new Error(`Could not load sample ${s.file}`);
  return new File([await res.blob()], s.file, { type: "image/png" });
}
