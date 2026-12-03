"""Protection of non-translatable spans + post-translation integrity checks.

Model-agnostic: the translator is injected as ``translate_batch(list[str]) -> list[str]``.

Strategy for one text block
  1. find protected spans (math, URLs, e-mails, citations, quantities with units,
     code-like identifiers);
  2. replace each with a placeholder, split into sentences, translate in one batch;
  3. restore placeholders.  If any placeholder is lost / duplicated / mangled, fall
     back to *span-wise* translation: the text between protected spans is translated
     separately and the protected spans are re-inserted verbatim in source order
     (deterministic, exact preservation, lower fluency) and a warning is emitted;
  4. verify: every protected span present exactly as often as in the source, every
     number preserved, Devanagari present, no runaway repetition, plausible length,
     limited untranslated English.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Optional

TranslateBatch = Callable[[list[str]], list[str]]

UNITS = (r"kg|g|mg|km|m|cm|mm|nm|µm|μm|s|ms|µs|ns|min|h|Hz|kHz|MHz|GHz|N|kN|J|kJ|eV|keV|MeV|W|kW|MW|"
         r"V|mV|kV|A|mA|Ω|ohm|Pa|kPa|MPa|atm|K|°C|°F|mol|L|mL|dB|bit|bits|B|KB|MB|GB|TB|"
         r"m/s|m/s²|m/s\^2|km/h|rad|sr|cd|lm|lx|T|Wb|C|F|H|%")

# Order matters: earlier alternatives win.
_PROTECT_PATTERNS = [
    ("math", r"\$\$.+?\$\$"),
    ("math", r"\\\[.+?\\\]"),
    ("math", r"(?<![\\$])\$[^$\n]+?(?<!\\)\$"),
    ("math", r"\\\(.+?\\\)"),
    ("url", r"\bhttps?://[^\s<>\"]+[^\s<>\".,;:)]"),
    ("email", r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    ("citation", r"\[\d+(?:\s*[,–-]\s*\d+)*\]"),
    # numeric intervals / pairs: "[0, 1)", "(2014, 2016)", "[8, 4.2]" -- on real pages the
    # model closed a half-open interval and dropped "4.2" (reconstruction v1)
    ("interval", r"[\[(]\s*[+-]?\d+(?:\.\d+)?\s*,\s*[+-]?\d+(?:\.\d+)?\s*[\])]"),
    # number + (compound) unit: "5 kg", "9.8 m/s²", "1000 kg/m³", "3 N·m", "2 m s^-1"
    ("quantity", r"(?<![\w.])[+-]?\d+(?:[.,]\d+)*(?:\s?[x×]\s?10\^?[-−]?\d+)?\s?(?:" + UNITS + r")"
                 r"(?:\s?[/·]\s?(?:" + UNITS + r"))*(?:[²³¹⁻]+|\^[-−]?\d+)?(?![\w])"),
    ("code", r"\b[A-Za-z_]+(?:_[A-Za-z0-9]+)+\b|\b[a-z]+[A-Z][A-Za-z0-9]*\(?\)?"),
    # decimals and section numbers: "2.3" -> "2. 3" and "4.3, 4.4" -> "4.3,4" seen in v1
    ("number", r"(?<![\w.])\d+(?:\.\d+)+(?!\w|\.\d)"),
    # isolated single-letter variables the parser left as plain text ("mass m moving with
    # speed v").  Excludes the words a/A/I, abbreviations (e.g.), hyphenations (x-axis),
    # possessives and letters glued to digits.
    ("variable", r"(?<![\w$\\.'’-])[b-zB-HJ-Z](?![\w$\\'’-]|\.\w)"),
]
PROTECT_RE = re.compile("|".join(f"(?P<{n}{i}>{p})" for i, (n, p) in enumerate(_PROTECT_PATTERNS)), re.S)

SYMBOLS = set("²³¹⁰⁴⁵⁶⁷⁸⁹⁻⁺°ΩµμΔπ∞≤≥≠±×÷√∑∫∂∇‰")
# thousands separators only before exactly 3 digits, so "(2014,2016)" is two numbers
NUMBER_RE = re.compile(r"\d+(?:,\d{3}(?!\d))*(?:\.\d+)?")
DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
LATIN_WORD_RE = re.compile(r"\b[A-Za-z][A-Za-z'-]{2,}\b")

# Placeholder must (a) survive the tokenizer intact, (b) not be translated, (c) be
# unambiguous on restore.  Configurable so the empirically best style can be chosen.
PLACEHOLDER_STYLES = {
    # IndicProcessor replaces URL-like strings with <ID#> placeholders internally and
    # restores them after decoding (official toolkit mechanism).
    "url": lambda i: f"https://p{i}.x",
    "bracket": lambda i: f"[[{i}]]",
    "token": lambda i: f"ZXQ{i}QXZ",
}


@dataclass
class Span:
    kind: str
    text: str
    start: int
    end: int


@dataclass
class BlockTranslation:
    text: Optional[str]
    method: str  # masked | spanwise | copied | failed
    warnings: list[str] = field(default_factory=list)
    protected: list[Span] = field(default_factory=list)
    checks: dict = field(default_factory=dict)


def find_protected(text: str) -> list[Span]:
    spans = []
    for m in PROTECT_RE.finditer(text):
        kind = re.sub(r"\d+$", "", m.lastgroup or "x")
        spans.append(Span(kind, m.group(), m.start(), m.end()))
    return spans


# ----------------------------------------------------------------------------- sentences
_ABBREV = {"fig", "figs", "eq", "eqs", "e.g", "i.e", "et al", "etc", "vs", "approx", "no", "nos",
           "sec", "ch", "cf", "ref", "refs", "dr", "prof", "mr", "mrs", "ms", "st", "vol", "pp",
           "p", "resp", "max", "min", "const", "viz", "al", "jan", "feb", "mar", "apr", "jun", "jul",
           "aug", "sep", "sept", "oct", "nov", "dec", "tab", "thm", "def", "prop", "lem", "cor"}


def split_sentences(text: str) -> list[str]:
    """Conservative English sentence splitter (keeps abbreviations/decimals intact)."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    out, start = [], 0
    for m in re.finditer(r"[.!?](?=\s+[\"'(\[]?[A-Z0-9])", text):
        end = m.end()
        raw_prev = text[start:m.start()].rsplit(" ", 1)[-1]
        prev = raw_prev.lower().rstrip(".")
        # abbreviations, and single *uppercase* initials ("J. Smith"); a lowercase single
        # letter is usually a unit ("3.5 m.") or variable and does end the sentence.
        if prev in _ABBREV or (len(raw_prev) == 1 and raw_prev.isupper()):
            continue
        out.append(text[start:end].strip())
        start = end
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


def chunk_long(sentence: str, max_words: int = 60) -> list[str]:
    """Split an over-long sentence at ; or , boundaries, then by words (never truncate)."""
    words = sentence.split()
    if len(words) <= max_words:
        return [sentence]
    for sep in ["; ", ", "]:
        parts = sentence.split(sep)
        if len(parts) > 1:
            chunks, cur = [], ""
            for p in parts:
                cand = (cur + sep + p) if cur else p
                if len(cand.split()) > max_words and cur:
                    chunks.append(cur + sep.strip())
                    cur = p
                else:
                    cur = cand
            chunks.append(cur)
            if all(len(c.split()) <= max_words for c in chunks):
                return chunks
            return [x for c in chunks for x in chunk_long(c, max_words)]
    return [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]


def segment(text: str, max_words: int = 60) -> list[str]:
    return [c for s in split_sentences(text) for c in chunk_long(s, max_words)]


# ----------------------------------------------------------------------------- checks
def numbers_in(s: str) -> list[str]:
    s = s.translate(DEVANAGARI_DIGITS)
    return sorted(n.replace(",", "") for n in NUMBER_RE.findall(s))


def _multiset_missing(src: list[str], dst: list[str]) -> list[str]:
    pool = list(dst)
    missing = []
    for x in src:
        if x in pool:
            pool.remove(x)
        else:
            missing.append(x)
    return missing


def strip_spans(text: str, spans: list[Span]) -> str:
    for s in sorted(spans, key=lambda s: -s.start):
        text = text[:s.start] + " " + text[s.end:]
    return text


def has_repetition(s: str, n: int = 4, times: int = 3) -> bool:
    toks = s.split()
    seen: dict = {}
    for i in range(len(toks) - n + 1):
        g = tuple(toks[i:i + n])
        seen[g] = seen.get(g, 0) + 1
        if seen[g] >= times:
            return True
    return False


ALLOWED_LATIN = {"kg", "cm", "mm", "km", "Hz", "SI", "CPU", "GPU", "RAM", "DNA", "pH", "API", "AI", "ML",
                 "IoT", "PDF", "HTTP", "TCP", "IP", "LED", "AC", "DC", "OCR", "LaTeX", "et", "al"}


def verify_translation(source: str, translated: str, spans: list[Span],
                       glossary: Optional[dict] = None) -> tuple[list[str], dict]:
    warnings: list[str] = []
    checks: dict = {}
    # protected spans survive exactly, with the same multiplicity
    # Expected count = how many times the span was protected.  (A raw substring count made
    # str.count("s") count every letter s of the English source -> false "lost" flags.)
    lost = _lost_spans(translated, spans)
    checks["protected_total"] = len(spans)
    checks["protected_lost"] = len(lost)
    if lost:
        warnings.append("protected content altered/lost: " + "; ".join(x[:40] for x in lost[:5]))
    # numbers
    src_plain = strip_spans(source, [s for s in spans if s.kind in ("math", "url", "email", "code")])
    dst_plain = translated
    for s in spans:
        if s.kind in ("math", "url", "email", "code"):
            dst_plain = dst_plain.replace(s.text, " ")
    # technical symbols (superscripts, degree, ohm, micro, per-mille...) outside protected spans
    sym = lambda t: [c for c in t if c in SYMBOLS]
    lost_sym = _multiset_missing(sym(src_plain), sym(dst_plain))
    checks["symbols_missing"] = lost_sym
    if lost_sym:
        warnings.append(f"symbol(s) changed or missing in translation: {lost_sym[:8]}")
    miss = _multiset_missing(numbers_in(src_plain), numbers_in(dst_plain))
    checks["numbers_missing"] = miss
    if miss:
        warnings.append(f"number(s) changed or missing in translation: {miss[:8]}")
    # script / omission / hallucination heuristics
    src_alpha = sum(c.isalpha() for c in src_plain)
    if src_alpha and not DEVANAGARI_RE.search(translated):
        warnings.append("no Devanagari in translation; review")
    deva = len(DEVANAGARI_RE.findall(translated))
    ratio = deva / src_alpha if src_alpha else None
    checks["length_ratio"] = None if ratio is None else round(ratio, 3)
    if ratio is not None and src_alpha >= 25 and (ratio < 0.45 or ratio > 2.6):
        warnings.append(f"suspicious length ratio {ratio:.2f} (possible omission/hallucination)")
    if has_repetition(translated):
        warnings.append("repeated n-grams in translation (possible hallucination loop)")
    latin = [w for w in LATIN_WORD_RE.findall(strip_protected_text(translated, spans)) if w not in ALLOWED_LATIN]
    src_words = max(1, len(LATIN_WORD_RE.findall(src_plain)))
    checks["untranslated_latin_words"] = latin[:20]
    if len(latin) / src_words > 0.3 and len(latin) >= 3:
        warnings.append(f"{len(latin)} English word(s) left untranslated: {latin[:6]}")
    # terminology
    if glossary:
        term_issues = glossary_check(source, translated, glossary)
        checks["terminology_issues"] = term_issues
        if term_issues:
            warnings.append("terminology review: " + "; ".join(term_issues[:4]))
    return warnings, checks


def _token_re(t: str) -> re.Pattern:
    """A protected span as a whole token: a variable "s" never matches inside a word."""
    return re.compile((r"(?<![A-Za-z0-9])" if t[0].isalnum() else "") + re.escape(t)
                      + (r"(?![A-Za-z0-9])" if t[-1].isalnum() else ""))


def _lost_spans(translated: str, spans: list[Span]) -> list[str]:
    need: dict[str, int] = {}
    for sp in spans:
        need[sp.text] = need.get(sp.text, 0) + 1
    work, lost = translated, []
    # longest first, consuming matches, so the variable "v" is not credited by the "v"
    # inside a restored math span "$r_{v}$"
    for t in sorted(need, key=len, reverse=True):
        rx = _token_re(t)
        have = len(rx.findall(work))
        if have < need[t]:
            lost += [t] * (need[t] - have)
        work = rx.sub(" ", work)
    return lost


def strip_protected_text(s: str, spans: list[Span]) -> str:
    # longest first (stripping "v" first used to break "$\operatorname{b}_{v}$" apart and
    # report "operatorname" as untranslated English)
    for t in sorted({sp.text for sp in spans}, key=len, reverse=True):
        s = _token_re(t).sub(" ", s)
    return s


def glossary_check(source: str, translated: str, glossary: dict) -> list[str]:
    """glossary: {english_term: [acceptable hindi renderings]}. Soft check only."""
    issues = []
    low = source.lower()
    for en, his in glossary.items():
        if re.search(r"\b" + re.escape(en.lower()) + r"s?\b", low):
            if not any(unicodedata.normalize("NFC", h) in unicodedata.normalize("NFC", translated) for h in his):
                issues.append(f"'{en}' expected one of {his}")
    return issues


# ----------------------------------------------------------------------------- core
def mask(text: str, spans: list[Span], style: str = "url") -> tuple[str, list[str]]:
    mk = PLACEHOLDER_STYLES[style]
    marks = [mk(i) for i in range(len(spans))]
    out = text
    for i in reversed(range(len(spans))):
        s = spans[i]
        out = out[:s.start] + marks[i] + out[s.end:]
    return out, marks


def unmask(translated: str, spans: list[Span], marks: list[str]) -> Optional[str]:
    """Restore placeholders; None if any placeholder is missing or duplicated."""
    if not all(translated.count(m) == 1 for m in marks):
        return None
    # placeholders must not overlap each other's text (e.g. p1 inside p10): guaranteed by
    # the trailing ".x" / delimiter in every style.
    for m, s in zip(marks, spans):
        translated = translated.replace(m, s.text)
    return translated


def translate_segments(segments: list[str], translate_batch: TranslateBatch) -> list[str]:
    idx = [i for i, s in enumerate(segments) if re.search(r"[A-Za-z]", s)]
    out = list(segments)
    if idx:
        res = translate_batch([segments[i] for i in idx])
        if len(res) != len(idx):
            raise RuntimeError("translator returned wrong number of outputs")
        for i, r in zip(idx, res):
            out[i] = r
    return out


def translate_text(text: str, translate_batch: TranslateBatch, *, style: str = "url",
                   max_words: int = 60, glossary: Optional[dict] = None) -> BlockTranslation:
    spans = find_protected(text)
    if not re.search(r"[A-Za-z]", strip_spans(text, spans)):
        # nothing translatable (pure math / numbers / ids): copy verbatim
        return BlockTranslation(text, "copied", [], spans, {"protected_total": len(spans), "protected_lost": 0})
    masked, marks = mask(text, spans, style)
    segs = segment(masked, max_words)
    # sentence splitting must not cut through a placeholder
    if any(sum(seg.count(m) for seg in segs) != 1 for m in marks):
        segs = [re.sub(r"\s+", " ", masked).strip()]
    warnings: list[str] = []
    candidate = None
    method = "masked"
    try:
        translated_segs = translate_segments(segs, translate_batch)
        candidate = unmask(" ".join(t.strip() for t in translated_segs), spans, marks)
    except Exception as e:  # inference error on the masked path -> try spanwise
        warnings.append(f"masked translation error: {type(e).__name__}: {str(e)[:120]}")
    if candidate is None:
        method = "spanwise"
        warnings.append("placeholder not preserved by model; span-wise fallback used (check fluency)")
        pieces, pos = [], 0
        for s in spans:
            pieces.append(("t", text[pos:s.start]))
            pieces.append(("p", s.text))
            pos = s.end
        pieces.append(("t", text[pos:]))
        tsegs: list[str] = []
        owners: list[int] = []
        for k, (kind, val) in enumerate(pieces):
            if kind == "t" and val.strip():
                for c in segment(val, max_words):
                    tsegs.append(c)
                    owners.append(k)
        try:
            outs = translate_segments(tsegs, translate_batch)
        except Exception as e:
            return BlockTranslation(None, "failed", warnings + [f"translation failed: {type(e).__name__}: {str(e)[:150]}"], spans)
        buf: dict = {}
        for k, o in zip(owners, outs):
            buf.setdefault(k, []).append(o.strip())
        parts = []
        for k, (kind, val) in enumerate(pieces):
            if kind == "p":
                parts.append(val)
            elif k in buf:
                parts.append(" ".join(buf[k]))
            elif val.strip():
                parts.append(val.strip())
        candidate = re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()
    w, checks = verify_translation(text, candidate, spans, glossary)
    return BlockTranslation(candidate, method, warnings + w, spans, checks)
