"""Build the English->Hindi fine-tuning splits from Shiksha (technical, CC BY 4.0) and FLORES-200 (general, CC BY-SA 4.0).

Splits (all deterministic, seed 13):
  train.jsonl.gz       Shiksha train, cleaned, minus the validation lectures, minus anything in any test set
  valid.jsonl.gz       2,000 pairs from Shiksha *train* lectures held out whole (no lecture shared with train)
  test_shiksha.jsonl.gz  2,000 pairs sampled from the official Shiksha test split (lectures disjoint from train),
                       same quality filter as train, sentences that also occur in train removed
  test_flores.jsonl.gz FLORES-200 devtest eng_Latn -> hin_Deva, all 1,012 sentences, unfiltered
Cleaning: NFC, whitespace; 3-80 English words; script checks; hi/en word-count ratio 0.6-2.2; Shiksha alignment
score >= 0.75; exact de-duplication on the normalised English side.
Usage: python prepare_data.py <raw_dir> <out_dir>
"""
import glob
import gzip
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd

RAW, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
SEED, EN, HI = 13, 0, 3
MIN_SCORE, N_VALID, N_TEST = 0.75, 2000, 2000
stats: dict = {"seed": SEED, "min_score": MIN_SCORE}

LATIN = re.compile(r"[A-Za-z]")
DEVA = re.compile(r"[ऀ-ॿ]")
LETTER = re.compile(r"[^\W\d_]")


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip()


def key(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower()).strip()


def enhi(df):
    a = df[(df.src_lang == EN) & (df.tgt_lang == HI)]
    b = df[(df.src_lang == HI) & (df.tgt_lang == EN)].rename(columns={"src_text": "tgt_text", "tgt_text": "src_text"})
    out = pd.concat([a, b], ignore_index=True)[["src_text", "tgt_text", "score", "course_id", "lecture_id"]]
    out = out.rename(columns={"src_text": "en", "tgt_text": "hi"})
    out["en"], out["hi"] = out.en.map(clean), out.hi.map(clean)
    return out


def quality(df, name):
    n0 = len(df)
    ew, hw = df.en.str.split().str.len(), df.hi.str.split().str.len()
    # share of Latin letters among letters (English side); Devanagari vs Latin characters (Hindi side, code-mix allowed)
    lat = df.en.map(lambda s: len(LATIN.findall(s)) / max(1, len(LETTER.findall(s))))
    dev = df.hi.map(lambda s: len(DEVA.findall(s)) / max(1, len(DEVA.findall(s)) + len(LATIN.findall(s))))
    keep = ((ew >= 3) & (ew <= 80) & (lat >= 0.8) & (dev >= 0.5) & ((hw / ew).between(0.6, 2.2))
            & (df.score >= MIN_SCORE))
    df = df[keep].copy()
    df["k"] = df.en.map(key)
    df = df.sort_values("score", ascending=False).drop_duplicates("k").sort_index()
    stats[f"{name}_raw"], stats[f"{name}_clean"] = n0, len(df)
    return df


train = quality(enhi(pd.concat(pd.read_parquet(f) for f in sorted(glob.glob(str(RAW / "shiksha_train_*.parquet"))))), "shiksha_train")
test = quality(enhi(pd.read_parquet(RAW / "shiksha_test.parquet")), "shiksha_test")

fl = RAW / "flores200_dataset"
fl_dev_en = (fl / "dev/eng_Latn.dev").read_text(encoding="utf-8").splitlines()
fl_dt_en = (fl / "devtest/eng_Latn.devtest").read_text(encoding="utf-8").splitlines()
fl_dt_hi = (fl / "devtest/hin_Deva.devtest").read_text(encoding="utf-8").splitlines()
assert len(fl_dt_en) == len(fl_dt_hi) == 1012

# test sentences that also occur in train are dropped from the test sample
train_keys = set(train.k)
test = test[~test.k.isin(train_keys)]
stats["shiksha_test_after_train_overlap_removed"] = len(test)
test = test.sample(N_TEST, random_state=SEED)

# validation: whole lectures from train, until N_VALID pairs
lectures = train[["course_id", "lecture_id"]].drop_duplicates().sample(frac=1.0, random_state=SEED)
chosen, n = [], 0
for c, l in lectures.itertuples(index=False):
    chosen.append((c, l)); n += int(((train.course_id == c) & (train.lecture_id == l)).sum())
    if n >= N_VALID:
        break
lec_idx = pd.MultiIndex.from_frame(train[["course_id", "lecture_id"]])
in_valid = lec_idx.isin(chosen)
valid = train[in_valid].sample(N_VALID, random_state=SEED)
train = train[~in_valid]

# decontaminate train against every evaluation set
block = set(test.k) | set(valid.k) | {key(clean(s)) for s in fl_dev_en + fl_dt_en}
n_before = len(train)
train = train[~train.k.isin(block)].sample(frac=1.0, random_state=SEED)
stats["train_removed_by_decontamination"] = n_before - len(train)
stats.update(train=len(train), valid=len(valid), test_shiksha=len(test), test_flores=len(fl_dt_en),
             valid_lectures=len(chosen), train_courses=int(train.course_id.nunique()))


def dump(name, rows):
    p = OUT / f"{name}.jsonl.gz"
    with gzip.open(p, "wt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    stats[f"sha256_{name}"] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]


cols = lambda df: [{"en": e, "hi": h, "score": round(float(s), 4)} for e, h, s in zip(df.en, df.hi, df.score)]
dump("train", cols(train))
dump("valid", cols(valid))
dump("test_shiksha", cols(test))
dump("test_flores", [{"en": clean(e), "hi": clean(h)} for e, h in zip(fl_dt_en, fl_dt_hi)])
stats["train_en_words_mean"] = round(float(train.en.str.split().str.len().mean()), 1)
(OUT / "prep_stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
print(json.dumps(stats, indent=1))
