"""Check label encoding round-trip and that the saved fine-tuned model reloads and translates."""
import gzip, json, sys
sys.path.insert(0, "/mnt/d/technical-document-ai/technical_mvp/src")
from transformers import AutoTokenizer
from IndicTransToolkit.processor import IndicProcessor
from techdoc.translation import IndicTrans2Translator
snap = "/home/ronit/ft-input/model"
tok = AutoTokenizer.from_pretrained(snap, trust_remote_code=True)
rows = [json.loads(l) for l in gzip.open("/home/ronit/ft-input/data/train.jsonl.gz", "rt", encoding="utf-8")][:3]
ip = IndicProcessor(inference=False)
tgt = ip.preprocess_batch([r["hi"] for r in rows], src_lang="hin_Deva", is_target=True)
y = tok(text_target=tgt)["input_ids"]
for t, ids in zip(tgt, y):
    print("eos last:", ids[-1] == tok.eos_token_id, "| roundtrip ok:", tok.decode(ids, skip_special_tokens=True).replace(" ", "") == t.replace(" ", ""))
src = ip.preprocess_batch([rows[0]["en"]], src_lang="eng_Latn", tgt_lang="hin_Deva")
print("src tokens head:", tok.convert_ids_to_tokens(tok(src)["input_ids"][0])[:6])
tr = IndicTrans2Translator("/home/ronit/ft-dry/ft/model", device="cpu", fp16=False, num_beams=2, revision=None)
print("reload ok:", tr.translate_batch(["The current through the resistor is 2 A."]))
