/** Sample pages served from /public/samples (byte-identical to the batch-run inputs). */
export type Sample = { file: string; title: string; kind: string; attribution?: { text: string; href: string } };

const CC = "CC BY 4.0";
export const SAMPLES: Sample[] = [
  { file: "syn_math_calculus.png", title: "Quadratics and integrals", kind: "Synthetic textbook page" },
  { file: "syn_physics_newton.png", title: "Newton's second law", kind: "Synthetic textbook page" },
  { file: "syn_cs_two_column.png", title: "Binary search (two columns)", kind: "Synthetic paper page" },
  { file: "syn_exam_physics.png", title: "Physics exam sheet", kind: "Synthetic exam page" },
  {
    file: "arxiv_math_bernoulli_p5.png",
    title: "Bernoulli energy, p. 5",
    kind: "arXiv math paper",
    attribution: { text: `arXiv:2612.03754 · ${CC}`, href: "https://arxiv.org/abs/2612.03754" },
  },
  {
    file: "arxiv_physics_2col_eq_p3.png",
    title: "Shaderous hydrodynamics, p. 3",
    kind: "arXiv physics paper (two columns)",
    attribution: { text: `arXiv:2611.31162 · ${CC}`, href: "https://arxiv.org/abs/2611.31162" },
  },
  {
    file: "arxiv_physics_2col_fig_p5.png",
    title: "Shaderous hydrodynamics, p. 5",
    kind: "arXiv physics paper (figures)",
    attribution: { text: `arXiv:2611.31162 · ${CC}`, href: "https://arxiv.org/abs/2611.31162" },
  },
  {
    file: "arxiv_cs_rank_p5.png",
    title: "Coalitional rank manipulation, p. 5",
    kind: "arXiv CS paper",
    attribution: { text: `arXiv:2612.04355 · ${CC}`, href: "https://arxiv.org/abs/2612.04355" },
  },
];

export async function sampleAsFile(s: Sample): Promise<File> {
  const res = await fetch(`/samples/${s.file}`);
  if (!res.ok) throw new Error(`Could not load sample ${s.file}`);
  return new File([await res.blob()], s.file, { type: "image/png" });
}
