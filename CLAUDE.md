# CLAUDE.md — techdoc (English→Hindi technical document MVP)

## Ground rules
- Zero paid spend. Kaggle free CPU/T4 only, one account, private notebooks/datasets only.
- Fine-tuning is allowed since 2026-12-15 (user request): only the IndicTrans2 Shiksha run in `finetune/`
  (Kaggle GPU kernel `techdoc-20-finetune-shiksha`). The app keeps the base model until a fine-tuned one is adopted.
- Never print or commit credentials (`~/.kaggle/*`, HF token). HF token lives only in the Kaggle Secret `HF_TOKEN`
  attached to notebook 02.
- Do not load ML models locally (4 GB laptop GPU). All inference happens on Kaggle.
- Never fabricate predictions, timings or ground truth. Unmeasured → `null` + note; human metrics → "pending".

## Layout
- `src/techdoc/` — **single source of truth** for all logic (schema, layout, protect, translation, reconstruct, metrics, synthetic).
- `notebooks/src/*.py` — percent-format notebook sources. **Never edit generated `.ipynb` files**; run
  `python automation/build_kernels.py` which embeds `src/techdoc` + `configs/pipeline.json` into `kernels/<stage>/` and `notebooks/`.
- `automation/orchestrator.py` — the only thing that submits to Kaggle. State in `execution_state.json`; run logs/outputs in `runs/` (git-ignored).

## Commands
- Tests: `python -m pytest -q` (must pass before any push; `tests/test_kernels.py` builds every kernel and executes its config cell).
- Kaggle CLI: `python -m kaggle ...` (the `kaggle.exe` shim is blocked by Windows App Control). Run push/dataset commands with the folder as cwd and `-p .` (CLI 2.2.5 Windows path bug).
- `python automation/orchestrator.py --preflight | --stage <parser|translation|reconstruction|review> | --all | --resume | --status | --collect <stage>`
- KaTeX validity: `node automation/katex_check.js <result.json>...`
- Synthetic GT pages: `PYTHONPATH=src python -m techdoc.synthetic samples/synthetic` then copy to `data/techdoc-samples` and `kaggle datasets version`.

## Pins (see AUDIT.md for reasons)
paddlepaddle 3.2.2 (NOT 3.3.x on CPU), paddleocr[doc-parser] 3.8.0, transformers 4.53.2 (NOT ≥4.54), IndicTransToolkit 1.1.1, KaTeX 0.19.1 (≥0.18.2: GHSA-238p-pmpm-9mq7). Kaggle runtime is Python 3.13.

## Retry policy
Max 3 attempts per distinct failure signature; never resubmit an unchanged notebook after a code/model failure; transient (network/quota) may retry unchanged.
