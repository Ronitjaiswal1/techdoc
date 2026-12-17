## Analysis (run v3, written after reading the outputs)

**What improved.** On unseen lectures of the technical test set, chrF++ rose by 3.72 points and BLEU by 6.94.
The paired bootstrap interval for chrF++ (+3.15 to +4.12) excludes zero. On FLORES-200 (general news and
Wikipedia-style text) the change is −0.31 chrF++, and its interval (−0.70 to +0.10) includes zero. So the run gives
no evidence of catastrophic forgetting.

**Training curve.** Validation chrF++ reached its best value at step 800, after about 51k sentence pairs (21% of one
epoch), and then stayed flat (68.76 → 68.36). Validation loss kept falling until step 3,200 (0.934 → 0.899).
Early stopping ended the run at step 4,000, and the step-800 checkpoint was kept. Most of the gain therefore came
early: the model adapted quickly to the domain and to the translation style, and more data of the same kind did not
improve greedy chrF++ further. With one seed this cannot be separated from noise between nearby checkpoints, which
are within 0.4 chrF++ of each other.

**What changed in the translations: register, not only terminology.** Shiksha's references are translations of
spoken NPTEL lectures. In them, English technical words are often written phonetically in Devanagari. The
fine-tuned model learned this style:

| English | base model | fine-tuned | comment |
|---|---|---|---|
| Summing over all terms … | सभी शब्दों का **सारांश** … ("summary") | सभी शब्दों का **योग करने से** … | fixed (known error #13) |
| An array stores … | एक **सरणी** … | एक **ऐरे** … | both acceptable; the 22-sentence set's "श्रृंखला" error is fixed |
| mass 5 kg | 5 **कि. ग्रा.** | 5 **किलोग्राम** | better |
| … has mean zero … | का **माध्य** शून्य | का **मतलब** शून्य ("meaning") | worse: the fine-tuned model reintroduces known error #13 |
| The derivative of the integral … | समाकलन का व्युत्पन्न मूल फलन | इंटीग्रल का डेरिवेटिव ओरिजिनल फंक्शन | lecture style (transliterated) |
| The current through the resistor … | प्रतिरोधक … धारा | रेसिस्टर … करंट | lecture style (transliterated) |
| A 12 V battery … | एक 12 V बैटरी | **A** 12 V बैटरी | error: the article "A" left in English |

The project glossary was written for formal textbook (NCERT/CSTT) terminology, and it now flags 2 of 26 terms instead
of 1. The Latin-script share of output words on the Shiksha test rose from 1.3% to 2.4% (references: 2.7%).

**Interpretation.** The fine-tuned model is measurably closer to how Indian engineering lecturers translate technical
English. It is not uniformly better for formal written documents, where textbook terms (माध्य, व्युत्पन्न, प्रतिरोधक) are
expected. Which model is "better" depends on the target reader. This should be settled by a human rating on real
documents, not by these metrics alone.

**Integration with the techdoc pipeline.** Fine-tuning did not break span protection. All 22 test sentences still take
the masked path, 0/39 protected items are lost, and there are no number issues. The fine-tuned model can be swapped in
without changing the masking code.

**COMET.** Not measured. `unbabel-comet` 2.2.6 installed, but its import failed on Kaggle's image
(`ImportError: cannot import name 'runtime_version' from 'google.protobuf'`, a protobuf version conflict). The rest of
the run was unaffected.

**Decision.** The application keeps the base model by default for now. Adopting the fine-tuned model, or offering it as
a "lecture style" option, waits for a small human evaluation on real documents.
