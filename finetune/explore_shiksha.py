"""Explore the English-Hindi part of SPRINGLab/shiksha (CC BY 4.0): sizes, scores, train/test overlap."""
import glob
import pandas as pd

D = "/home/ronit/ft-data"
EN, HI = 0, 3


def enhi(df):
    a = df[(df.src_lang == EN) & (df.tgt_lang == HI)][["src_text", "tgt_text", "score", "course_id", "lecture_id"]]
    b = df[(df.src_lang == HI) & (df.tgt_lang == EN)].rename(columns={"src_text": "tgt_text", "tgt_text": "src_text"})
    b = b[["src_text", "tgt_text", "score", "course_id", "lecture_id"]]
    return pd.concat([a.assign(dir="en>hi"), b.assign(dir="hi>en")], ignore_index=True)


test = enhi(pd.read_parquet(f"{D}/shiksha_test.parquet"))
train = enhi(pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"{D}/shiksha_train_*.parquet"))]))
for name, df in [("train", train), ("test", test)]:
    print(f"== {name}: {len(df)} rows; by direction {df.dir.value_counts().to_dict()}")
    print("   unique en:", df.src_text.nunique(), " courses:", df.course_id.nunique())
    print("   score quantiles:", df.score.quantile([0, .1, .25, .5, .75, .9]).round(3).to_dict())
    w = df.src_text.str.split().str.len()
    print("   en words quantiles:", w.quantile([.05, .5, .95, .99]).to_dict())
co = set(train.course_id) & set(test.course_id)
print("courses shared train/test:", len(co), "of", test.course_id.nunique())
lec = set(zip(train.course_id, train.lecture_id)) & set(zip(test.course_id, test.lecture_id))
print("lectures shared:", len(lec))
norm = lambda s: s.str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
ov = set(norm(train.src_text)) & set(norm(test.src_text))
print("test en sentences also in train (exact, normalized):", len(ov), "of", test.src_text.nunique())
print("\nexamples (train):")
for _, r in train.sample(8, random_state=1).iterrows():
    print(f"  [{r.score:.2f}] {r.src_text}\n         {r.tgt_text}")
