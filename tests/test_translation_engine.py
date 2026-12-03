"""Engine-level regression tests with fake model components (no torch weights needed)."""
import types

import pytest

torch = pytest.importorskip("torch")
from techdoc.translation import IndicTrans2Translator, TruncationError  # noqa: E402


class FifoProcessor:
    """Mimics IndicProcessor: preprocess enqueues placeholder maps, postprocess dequeues."""
    queue = []  # shared across instances only if the engine reuses one -> we check per instance

    def __init__(self, inference=True):
        self.q = []

    def preprocess_batch(self, batch, src_lang, tgt_lang):
        self.q.append(list(batch))
        return batch

    def postprocess_batch(self, sents, lang):
        src = self.q.pop(0)
        assert len(src) == len(sents)
        return [f"HI[{s}]" for s in src]  # output tied to the *queued* source


class FakeTok:
    def __call__(self, pre, **kw):
        n = max(len(s.split()) for s in pre)
        ids = torch.zeros((len(pre), n), dtype=torch.long)
        return types.SimpleNamespace(__getitem__=None) if False else _Enc(ids)

    def batch_decode(self, out, **kw):
        return ["x"] * out.shape[0]


class _Enc(dict):
    def __init__(self, ids):
        super().__init__(input_ids=ids, attention_mask=ids)

    def to(self, device):
        return self


class FakeModel:
    def generate(self, input_ids, attention_mask, **kw):
        return torch.zeros((input_ids.shape[0], 5), dtype=torch.long)


def make(max_input_tokens=5, batch_size=8):
    tr = IndicTrans2Translator.__new__(IndicTrans2Translator)
    tr.torch, tr.device = torch, "cpu"
    tr.batch_size, tr.num_beams = batch_size, 1
    tr.max_input_tokens, tr.max_new_tokens = max_input_tokens, 256
    tr.tokenizer, tr.model, tr._ip_cls, tr.ip = FakeTok(), FakeModel(), FifoProcessor, None
    tr.calls = tr.sentences = 0
    return tr


def test_truncation_does_not_desync_placeholder_queue():
    tr = make(max_input_tokens=5)
    long = "w " * 10
    out = tr.translate_batch(["short one", "another short"])
    assert out == ["HI[short one]", "HI[another short]"]
    with pytest.raises(TruncationError):
        tr.translate_batch([long])            # preprocess ran, postprocess did not
    out = tr.translate_batch(["third short"])  # must map to its own source, not the long one
    assert out == ["HI[third short]"]


def test_long_sentence_in_batch_is_isolated():
    tr = make(max_input_tokens=5)
    with pytest.raises(TruncationError):
        tr.translate_batch(["ok", "w " * 10])
