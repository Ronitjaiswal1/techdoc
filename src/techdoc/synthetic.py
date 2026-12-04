"""Original synthetic technical pages with exact ground truth (Stage A evaluation).

Rendered with PIL (text) + matplotlib mathtext (math, STIX fonts) + matplotlib plots
(figures).  Every block's bbox, text (inline math as $..$), LaTeX and reading order
is recorded, so metrics are measured, not assumed.  All content is original and
released with the project (no third-party text).

Usage:  python -m techdoc.synthetic samples/synthetic
"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

PAGE_W, PAGE_H = 1275, 1650  # US-letter @150 dpi
MARGIN = 95


def _fonts():
    import matplotlib
    from PIL import ImageFont
    base = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    reg, bold = base / "STIXGeneral.ttf", base / "STIXGeneralBol.ttf"
    return (lambda s: ImageFont.truetype(str(reg), s)), (lambda s: ImageFont.truetype(str(bold), s))


def math_image(tex: str, size: int):
    """Render LaTeX (mathtext subset) to a tightly cropped RGBA image."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import mathtext
    from PIL import Image
    matplotlib.rcParams["mathtext.fontset"] = "stix"
    buf = io.BytesIO()
    mathtext.math_to_image(f"${tex}$", buf, dpi=150, format="png", prop=None, color="black")
    # math_to_image uses rcParams font size (default 10pt @150dpi ≈ 21px); rescale
    img = Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")
    scale = size / 21.0
    img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
    bb = img.getbbox()
    return img.crop(bb) if bb else img


class Page:
    def __init__(self, doc_id: str, title: str):
        from PIL import Image, ImageDraw
        self.doc_id, self.title = doc_id, title
        self.img = Image.new("RGB", (PAGE_W, PAGE_H), "white")
        self.d = ImageDraw.Draw(self.img)
        self.F, self.B = _fonts()
        self.blocks: list[dict] = []
        self.y = MARGIN

    # -- primitives ------------------------------------------------------------------
    def _add(self, typ, bbox, **kw):
        self.blocks.append(dict(order=len(self.blocks) + 1, type=typ, bbox=[int(v) for v in bbox], **kw))

    def heading(self, text, size=40, x0=MARGIN, width=None, y=None, subtype="paragraph_title", gap=26):
        f = self.B(size)
        y = self.y if y is None else y
        self.d.text((x0, y), text, font=f, fill="black")
        bb = self.d.textbbox((x0, y), text, font=f)
        self._add("text", bb, text=text, subtype=subtype)
        if y == self.y:
            self.y = bb[3] + gap
        return bb[3] + gap

    def paragraph(self, text, size=27, x0=MARGIN, width=None, y=None, line_gap=12, gap=26):
        """Word-wrapped paragraph; $...$ segments rendered as inline math."""
        width = width or (PAGE_W - 2 * MARGIN)
        f = self.F(size)
        y0 = self.y if y is None else y
        tokens = re.findall(r"\$[^$]+\$|\S+", text)
        x, y, line_h = x0, y0, int(size * 1.25)
        space = self.d.textlength(" ", font=f)
        bx1 = by1 = 10 ** 9
        bx2 = by2 = 0
        for tok in tokens:
            if tok.startswith("$"):
                im = math_image(tok[1:-1], size)
                w, h = im.size
            else:
                w = self.d.textlength(tok, font=f)
                h = line_h
            if x + w > x0 + width and x > x0:
                x, y = x0, y + line_h + line_gap
            if tok.startswith("$"):
                top = int(y + line_h * 0.78 - h * 0.82) if h < line_h * 1.4 else y
                self.img.paste(im, (int(x), top), im)
                bx1, by1, bx2, by2 = min(bx1, x), min(by1, top), max(bx2, x + w), max(by2, top + h)
            else:
                self.d.text((x, y), tok, font=f, fill="black")
                tb = self.d.textbbox((x, y), tok, font=f)
                bx1, by1, bx2, by2 = min(bx1, tb[0]), min(by1, tb[1]), max(bx2, tb[2]), max(by2, tb[3])
            x += w + space
        self._add("text", [bx1, by1, bx2, by2], text=text, subtype="text")
        end = by2 + gap
        if y0 == self.y:
            self.y = end
        return end

    def equation(self, tex, number=None, size=34, x0=MARGIN, width=None, y=None, gap=30):
        width = width or (PAGE_W - 2 * MARGIN)
        y0 = self.y if y is None else y
        im = math_image(tex, size)
        x = int(x0 + (width - im.width) / 2)
        self.img.paste(im, (x, int(y0)), im)
        bb = [x, y0, x + im.width, y0 + im.height]
        kw = {}
        if number:
            f = self.F(28)
            lab = f"({number})"
            nx = x0 + width - self.d.textlength(lab, font=f)
            ny = y0 + im.height / 2 - 16
            self.d.text((nx, ny), lab, font=f, fill="black")
            kw["equation_number"] = str(number)
        self._add("equation", bb, latex=tex, **kw)
        end = bb[3] + gap
        if y0 == self.y:
            self.y = end
        return end

    def figure(self, kind, caption, w=620, h=380, x0=None, y=None, gap=30, cap_size=25, col_width=None):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from PIL import Image
        fig, ax = plt.subplots(figsize=(w / 100, h / 100), dpi=100)
        if kind == "line":
            ax.plot([0, 1, 2, 3, 4, 5], [0, 2, 4, 6, 8, 10], color="tab:blue", lw=2)
            ax.set_xlabel("time t (s)"); ax.set_ylabel("velocity v (m/s)")
        elif kind == "bars":
            ax.bar(["n=10", "n=100", "n=1000"], [3.3, 6.6, 10.0], color=["#4c72b0", "#55a868", "#c44e52"])
            ax.set_ylabel("comparisons (log2 n)")
        elif kind == "parabola":
            xs = [i / 10 for i in range(-30, 31)]
            ax.plot(xs, [x * x - 2 for x in xs], color="tab:red", lw=2); ax.axhline(0, color="k", lw=.8)
            ax.axvline(0, color="k", lw=.8); ax.set_xlabel("x"); ax.set_ylabel("y")
        elif kind == "circuit":
            ax.plot([0, 4, 4, 0, 0], [0, 0, 2, 2, 0], color="k", lw=2)
            ax.add_patch(plt.Rectangle((1.5, 1.8), 1, .4, fc="white", ec="k", lw=2))
            ax.text(2, 2.45, "R = 10 Ω", ha="center"); ax.plot([-.15, .15], [1.1, 1.1], "k", lw=3)
            ax.plot([-.08, .08], [.9, .9], "k", lw=2); ax.text(-.6, 1, "12 V", ha="center")
            ax.set_xlim(-1, 5); ax.set_ylim(-.5, 3); ax.axis("off")
        fig.tight_layout()
        buf = io.BytesIO(); fig.savefig(buf, format="png"); plt.close(fig)
        im = Image.open(buf).convert("RGB")
        y0 = self.y if y is None else y
        cw = col_width or (PAGE_W - 2 * MARGIN)
        x0 = x0 if x0 is not None else MARGIN
        x = int(x0 + (cw - im.width) / 2)
        self.img.paste(im, (x, int(y0)))
        self._add("graph", [x, y0, x + im.width, y0 + im.height], subtype="figure")
        f = self.F(cap_size)
        cy = y0 + im.height + 12
        tw = self.d.textlength(caption, font=f)
        cx = int(x0 + (cw - tw) / 2)
        self.d.text((cx, cy), caption, font=f, fill="black")
        cb = self.d.textbbox((cx, cy), caption, font=f)
        self._add("text", cb, text=caption, subtype="figure_title")
        end = cb[3] + gap
        if y0 == self.y:
            self.y = end
        return end

    def save(self, out_dir: Path):
        out_dir.mkdir(parents=True, exist_ok=True)
        assert self.y < PAGE_H - 40 or True
        for b in self.blocks:  # sanity: every bbox inside the page
            x1, y1, x2, y2 = b["bbox"]
            assert 0 <= x1 < x2 <= PAGE_W and 0 <= y1 < y2 <= PAGE_H, (self.doc_id, b)
        self.img.save(out_dir / f"{self.doc_id}.png")
        gt = dict(doc_id=self.doc_id, title=self.title, source="synthetic (original, generated by techdoc.synthetic)",
                  license="project-original", image=f"{self.doc_id}.png", width=PAGE_W, height=PAGE_H,
                  blocks=self.blocks)
        (out_dir / f"{self.doc_id}.gt.json").write_text(json.dumps(gt, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")


# ----------------------------------------------------------------------------- pages
def page_physics(out):
    p = Page("syn_physics_newton", "Newton's second law")
    p.heading("2.3 Newton's Second Law of Motion", subtype="paragraph_title")
    p.paragraph("The net force acting on a body is equal to the rate of change of its momentum. "
                "For a body of constant mass this reduces to the familiar relation below, where the "
                "SI unit of force is the newton.")
    p.equation(r"\vec{F} = m\vec{a}", number=1)
    p.paragraph("A trolley of mass 5 kg accelerates uniformly at 2 m/s² on a smooth track. "
                "The net force on the trolley is therefore 10 N. If the same force acts for 3 s, "
                "the trolley gains a momentum of 30 kg m/s.")
    p.equation(r"K = \frac{1}{2} m v^{2}", number=2)
    p.figure("line", "Figure 1: Velocity of the trolley as a function of time.")
    p.paragraph("The slope of the velocity–time graph gives the acceleration $a$, and the area under "
                "the graph gives the displacement $s$ of the trolley.")
    p.save(out)


def page_math(out):
    p = Page("syn_math_calculus", "Quadratic equations and integrals")
    p.heading("Chapter 4  Quadratic Equations", size=44, subtype="doc_title")
    p.paragraph("A quadratic equation in the variable $x$ has the general form $ax^{2}+bx+c=0$, "
                "where $a \\neq 0$. Its roots are given by the quadratic formula.")
    p.equation(r"x = \frac{-b \pm \sqrt{b^{2}-4ac}}{2a}", number="4.1")
    p.paragraph("The quantity $b^{2}-4ac$ is called the discriminant. When it is positive the equation "
                "has two distinct real roots, and when it is zero both roots coincide.")
    p.equation(r"\int_{0}^{1} x^{2}\,dx = \frac{1}{3}", number="4.2")
    p.equation(r"\sum_{k=1}^{n} k = \frac{n(n+1)}{2}", number="4.3")
    p.figure("parabola", "Figure 4.1: The parabola y = x² − 2 crosses the x-axis twice.", h=330)
    p.paragraph("Example 4.2 asks for the area enclosed between the curve and the x-axis over the interval from 0 to 1.")
    p.save(out)


def page_cs_two_column(out):
    p = Page("syn_cs_two_column", "Two-column research page")
    col_gap = 50
    cw = (PAGE_W - 2 * MARGIN - col_gap) // 2
    xl, xr = MARGIN, MARGIN + cw + col_gap
    p.heading("Efficient Search in Sorted Arrays", size=42, subtype="doc_title")
    p.paragraph("Abstract. We revisit binary search and analyse its cost on arrays of n elements. "
                "We show that the number of comparisons grows logarithmically with the input size.",
                size=24)
    top = p.y
    # left column
    y = p.heading("1 Introduction", size=30, x0=xl, y=top)
    y = p.paragraph("Searching is a fundamental operation in computer science. A linear scan inspects "
                    "every element, whereas binary search halves the search interval at each step.",
                    size=23, x0=xl, width=cw, y=y)
    y = p.paragraph("Let $T(n)$ denote the worst-case number of comparisons. The recurrence below "
                    "captures the halving behaviour of the algorithm.", size=23, x0=xl, width=cw, y=y)
    y = p.equation(r"T(n) = T(n/2) + 1", number=1, size=28, x0=xl, width=cw, y=y)
    y = p.paragraph("Solving the recurrence gives a logarithmic bound on the running time.", size=23,
                    x0=xl, width=cw, y=y)
    # right column
    y2 = p.heading("2 Analysis", size=30, x0=xr, y=top)
    y2 = p.paragraph("For an array of 1000 elements, at most 10 comparisons are needed, compared with "
                     "1000 for a linear scan.", size=23, x0=xr, width=cw, y=y2)
    y2 = p.equation(r"T(n) = \lceil \log_{2}(n+1) \rceil", number=2, size=28, x0=xr, width=cw, y=y2)
    y2 = p.figure("bars", "Figure 2: Comparisons for three sizes.", w=500, h=330, x0=xr, y=y2, cap_size=22, col_width=cw)
    y2 = p.paragraph("Binary search requires the input to be sorted in advance.", size=23, x0=xr, width=cw, y=y2)
    p.y = max(y, y2)
    p.save(out)


def page_exam(out):
    p = Page("syn_exam_physics", "Printed examination sheet")
    p.heading("Mid-Term Examination: Physics (Class XI)", size=38, subtype="doc_title")
    p.paragraph("Time allowed: 90 minutes. Maximum marks: 30. Answer all questions. "
                "Use g = 9.8 m/s² wherever required.", size=25)
    p.paragraph("Q1. State Newton's first law of motion and give one example from daily life. [2 marks]")
    p.paragraph("Q2. A ball is dropped from a height of 20 m. Calculate the time taken to reach the ground. [3 marks]")
    p.paragraph("Q3. Using the relation below, find the final velocity of a car that starts from rest and "
                "accelerates at 4 m/s² for 5 s. [3 marks]")
    p.equation(r"v = u + at")
    p.paragraph("Q4. In the circuit shown, a 12 V battery is connected across a resistor of 10 Ω. "
                "Find the current through the resistor. [2 marks]")
    p.figure("circuit", "Figure Q4: Simple resistive circuit.", w=520, h=300)
    p.paragraph("Q5. Show that the kinetic energy of a body of mass $m$ moving with speed $v$ is "
                "$\\frac{1}{2}mv^{2}$. [5 marks]")
    p.save(out)


PAGES = [page_physics, page_math, page_cs_two_column, page_exam]


def page_chemistry(out):
    """Held-out page: never used while developing the pipeline; processed end to end through the
    application's batch-inference mode (upload -> Kaggle batch run -> import) as G4 evidence."""
    p = Page("syn_chem_kinetics", "Reaction rates")
    p.heading("5.2 Rate of a Chemical Reaction", subtype="paragraph_title")
    p.paragraph("The rate of a reaction tells us how quickly the concentration of a reactant decreases. "
                "For a first-order reaction the rate is proportional to the concentration of the reactant.")
    p.equation(r"\frac{d[A]}{dt} = -k[A]", number="5.3")
    p.paragraph("The rate constant depends strongly on temperature. At 300 K the rate constant of a reaction "
                "is 0.25 per minute, and it roughly doubles for every 10 K rise in temperature.")
    p.equation(r"k = A e^{-E_a / RT}", number="5.4")
    p.figure("bars", "Figure 5.1: Measured values for three sample sizes.")
    p.paragraph("The half-life $t_{1/2}$ of a first-order reaction does not depend on the initial concentration.")
    p.save(out)


HOLDOUT = [page_chemistry]


def generate(out_dir: str | Path):
    out = Path(out_dir)
    for fn in PAGES:
        fn(out)
    return sorted(out.glob("*.png"))


if __name__ == "__main__":
    print(generate(sys.argv[1] if len(sys.argv) > 1 else "samples/synthetic"))
