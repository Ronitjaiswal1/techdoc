"""IndicTrans2 English→Hindi engine + document-level translation.

Heavy imports are lazy.  The engine follows the official AI4Bharat workflow:
IndicProcessor.preprocess_batch -> tokenizer -> model.generate -> decode ->
IndicProcessor.postprocess_batch.
"""
from __future__ import annotations

import time
from typing import Optional

from .protect import translate_text

SRC_LANG = "eng_Latn"
TGT_LANG = "hin_Deva"
DEFAULT_MODEL = "ai4bharat/indictrans2-en-indic-dist-200M"
# The model needs trust_remote_code=True (its modelling code lives in the repo), so a Hub download is pinned to
# the reviewed commit: a later push to the repo cannot change the code that runs.  Ignored for a local snapshot.
MODEL_REVISION = "2cfd0a20057756d756bf3e53528f492afc52f91a"


def _import_indic_processor():
    try:
        from IndicTransToolkit.processor import IndicProcessor  # toolkit >= 1.0
    except ImportError:  # older layout
        from IndicTransToolkit import IndicProcessor
    return IndicProcessor


class TruncationError(RuntimeError):
    """``partial`` (when set) holds the batch's outputs with ``None`` for the rows that were cut off."""

    def __init__(self, msg: str, partial: Optional[list] = None):
        super().__init__(msg)
        self.partial = partial


class IndicTrans2Translator:
    def __init__(self, model_name: str = DEFAULT_MODEL, device: Optional[str] = None,
                 fp16: Optional[bool] = None, batch_size: int = 16, num_beams: int = 5,
                 max_input_tokens: int = 256, max_new_tokens: int = 256, token: Optional[str] = None,
                 revision: Optional[str] = MODEL_REVISION):
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.fp16 = (self.device == "cuda") if fp16 is None else fp16
        self.batch_size, self.num_beams = batch_size, num_beams
        self.max_input_tokens, self.max_new_tokens = max_input_tokens, max_new_tokens
        t = time.perf_counter()
        self.tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True, token=token,
                                                       revision=revision)
        model = AutoModelForSeq2SeqLM.from_pretrained(
            model_name, trust_remote_code=True, token=token, revision=revision,
            torch_dtype=torch.float16 if self.fp16 else torch.float32)
        self.model = model.to(self.device).eval()
        self._ip_cls = _import_indic_processor()
        self.ip = None
        self.init_sec = time.perf_counter() - t
        self.model_name = model_name
        self.calls = 0
        self.sentences = 0

    def _generate(self, batch: list[str]) -> list[str]:
        torch = self.torch
        # IndicProcessor keeps placeholder maps in a FIFO queue filled by preprocess and
        # drained by postprocess; an exception in between would desynchronise a shared
        # instance and restore the WRONG placeholders in later sentences.  A fresh
        # processor per batch makes every batch self-contained.
        self.ip = self._ip_cls(inference=True)
        pre = self.ip.preprocess_batch(batch, src_lang=SRC_LANG, tgt_lang=TGT_LANG)
        enc = self.tokenizer(pre, truncation=False, padding="longest", return_tensors="pt",
                             return_attention_mask=True)
        if enc["input_ids"].shape[1] > self.max_input_tokens:
            raise TruncationError(f"input of {enc['input_ids'].shape[1]} tokens exceeds {self.max_input_tokens}")
        enc = enc.to(self.device)
        # A batch decodes until its longest row ends, so one row that fails to stop makes the whole batch
        # run to max_new_tokens.  Batches get a budget of twice the longest input (+16); a row that uses it
        # all is reported as cut off and redone on its own with the full max_new_tokens.
        limit = self.max_new_tokens
        if len(batch) > 1:
            limit = min(limit, 2 * enc["input_ids"].shape[1] + 16)
        with torch.inference_mode():
            out = self.model.generate(**enc, use_cache=True, min_length=0,
                                      max_new_tokens=limit, num_beams=self.num_beams,
                                      num_return_sequences=1)
        dec = self.tokenizer.batch_decode(out, skip_special_tokens=True, clean_up_tokenization_spaces=True)
        res = self.ip.postprocess_batch(dec, lang=TGT_LANG)
        if out.shape[1] >= limit:
            # Only rows without an end-of-sentence token were cut off; the others are complete.  (The decoder
            # start token is also EOS for IndicTrans2, so column 0 is skipped.)
            eos = self.model.generation_config.eos_token_id
            eos = torch.tensor(eos if isinstance(eos, list) else [eos], device=out.device)
            cut = (~torch.isin(out[:, 1:], eos).any(dim=1)).tolist()
            raise TruncationError("generation hit max_new_tokens (possible truncated output)",
                                  partial=[None if c else r for c, r in zip(cut, res)])
        return res

    def translate_batch(self, sentences: list[str]) -> list[str]:
        out: list[str] = []
        for i in range(0, len(sentences), self.batch_size):
            batch = sentences[i:i + self.batch_size]
            try:
                out.extend(self._generate(batch))
            except TruncationError as e:
                if len(batch) == 1:
                    raise
                # keep the rows that finished; redo only the cut-off ones (or all, if the input was too long)
                part = e.partial or [None] * len(batch)
                out.extend(r if r is not None else self._generate([s])[0] for s, r in zip(batch, part))
            self.calls += 1
        self.sentences += len(sentences)
        return out


def prefetching_batch(doc: dict, translate_batch, *, batch_size: int = 16, placeholder_style: str = "url",
                      glossary: Optional[dict] = None):
    """Return a ``translate_batch`` for :func:`translate_document` that is pre-filled with the whole page.

    ``translate_document`` asks for one text block at a time, so a page of 50 short blocks means 50 small
    GPU calls.  A dry run with an identity translator records the sentences every block will ask for on
    the normal (masked) path; they are translated once, de-duplicated, in length-sorted batches of
    ``batch_size``, and served from that cache.  Anything not in the cache (a span-wise fallback, or a
    batch that raised) goes to ``translate_batch`` as before, so failures behave exactly as without it.
    The cache is filled on the first call, so the caller's translation timer includes the batched work.
    """
    wanted: dict[str, None] = {}  # insertion-ordered set of sentences the page will ask for
    cache: dict[str, str] = {}
    state = {"filled": False}

    def record(sentences: list[str]) -> list[str]:
        wanted.update(dict.fromkeys(sentences))
        return list(sentences)

    def fill():
        state["filled"] = True
        for b in doc["blocks"]:
            if b["type"] == "text" and b.get("source_text"):
                try:
                    translate_text(b["source_text"], record, style=placeholder_style, glossary=glossary)
                except Exception:  # the dry run only gathers work; the real call handles this block
                    pass
        todo = sorted(wanted, key=len)
        for i in range(0, len(todo), batch_size):
            chunk = todo[i:i + batch_size]
            try:
                cache.update(zip(chunk, translate_batch(chunk)))
            except Exception:  # left out of the cache: the per-block call reproduces the error or fallback
                pass
        cached.prefetched = len(cache)

    def cached(sentences: list[str]) -> list[str]:
        if not state["filled"]:
            fill()
        miss = [s for s in dict.fromkeys(sentences) if s not in cache]
        if miss:
            got = dict(zip(miss, translate_batch(miss)))
            return [cache[s] if s in cache else got[s] for s in sentences]
        return [cache[s] for s in sentences]

    cached.prefetched = 0
    return cached


def translate_document(doc: dict, translate_batch, *, glossary: Optional[dict] = None,
                       placeholder_style: str = "url", progress=None) -> dict:
    """Translate every text block in-place. Returns per-block check details.

    ``progress(done, total)`` is called after each text block (real work done, not time)."""
    details = {}
    texts = [b for b in doc["blocks"] if b["type"] == "text"]
    for i, b in enumerate(texts):
        if progress:
            progress(i, len(texts))
        r = translate_text(b["source_text"], translate_batch, style=placeholder_style, glossary=glossary)
        b["translated_text"] = r.text
        b["translation_method"] = r.method
        b["warnings"].extend(r.warnings)
        details[b["block_id"]] = r.checks
    if progress:
        progress(len(texts), len(texts))
    return details
