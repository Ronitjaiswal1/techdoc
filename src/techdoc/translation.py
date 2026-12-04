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
    pass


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
        with torch.inference_mode():
            out = self.model.generate(**enc, use_cache=True, min_length=0,
                                      max_new_tokens=self.max_new_tokens, num_beams=self.num_beams,
                                      num_return_sequences=1)
        if out.shape[1] >= self.max_new_tokens:
            raise TruncationError("generation hit max_new_tokens (possible truncated output)")
        dec = self.tokenizer.batch_decode(out, skip_special_tokens=True, clean_up_tokenization_spaces=True)
        return self.ip.postprocess_batch(dec, lang=TGT_LANG)

    def translate_batch(self, sentences: list[str]) -> list[str]:
        out: list[str] = []
        for i in range(0, len(sentences), self.batch_size):
            batch = sentences[i:i + self.batch_size]
            try:
                out.extend(self._generate(batch))
            except TruncationError:
                if len(batch) == 1:
                    raise
                out.extend(self._generate([s])[0] for s in batch)  # isolate the long one
            self.calls += 1
        self.sentences += len(sentences)
        return out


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
