# Performance report (Phase 8)

Every number below comes from a recorded run. Sources:
- `reports/ml_metrics.json` and the run outputs under `runs/` (Kaggle CPU)
- `execution_state.json` (all Kaggle submissions)
- `reports/serving_latency.json` (`automation/measure_serving.py` against the Docker stack on this laptop)
- `docker image ls` and `docker stats`

Values that were not measured are marked **not measured**. No GPU run of the full pipeline exists, so GPU speed is
unknown, not estimated.

## 1. Model inference latency (Kaggle CPU, per page)

Runs: `techdoc-03-mvp-reconstruction` v2 (8 pages; parse times come from parser v5) and
`techdoc-13-batch-reconstruction` v1 (held-out page). Every page ran once, so these are single measurements.

| page | parse (PP-StructureV3, s) | translation (IndicTrans2, s) | total (s) | result dir |
|---|---|---|---|---|
| syn_physics_newton | 62.8 | 13.1 | 76.1 | 283 KB |
| syn_cs_two_column | 51.9 | 51.9 | 104.0 | 329 KB |
| syn_math_calculus | 114.1 | 9.8 | 124.0 | 336 KB |
| syn_chem_kinetics (held-out, batch mode) | 50.2 | 132.4 | 182.7 | 242 KB |
| syn_exam_physics | 73.9 | 139.1 | 213.1 | 308 KB |
| arxiv_physics_2col_eq_p3 | 104.1 | 271.3 | 375.6 | 1811 KB |
| arxiv_math_bernoulli_p5 | 372.1 | 71.5 | 443.8 | 716 KB |
| arxiv_physics_2col_fig_p5 | 187.9 | 280.3 | 468.4 | 1552 KB |
| arxiv_cs_rank_p5 | 765.2 | 187.1 | 952.5 | 1154 KB |

Summary:
- Median per page: synthetic 124 s, real arXiv 456 s (mean 560 s), all nine pages 213 s.
- The parser accounts for 61% of the summed time (1782 s) and translation for 39% (1157 s). Preprocessing takes 0.1–0.2 s and reconstruction rounds to 0.0 s.
- Translation time follows the amount of text, not the page count. syn_math_calculus is mostly formulas and translates in 9.8 s.
- Parse time on dense real pages varies 7× (104–765 s). The cause was not profiled further.

### Cold vs warm

| | measured |
|---|---|
| Parser model init (once per run) | 35.0 s (v2), 32.9 s (batch) |
| Translation model init (once per run) | 38.2 s (v2), 46.7 s (batch) |
| Kaggle batch job wall time, 1 page | parser 201 s; reconstruction 296 s |
| Kaggle job overhead beyond init + inference | about 115 s per job (container start, installs) |
| User-visible wait in batch mode, upload → result shown | **606 s** (held-out page, task `207ec078…`, `batch_wait` stage) |
| 8-page jobs | parser v5: 33.2 min; reconstruction v2: 20.3 min |

In batch mode the fixed cost per run is about 4 minutes of job overhead plus about 80 s of model init, so batching
several pages into one run amortizes it. Warm latency (models already loaded) equals the per-page parse +
translation numbers above. A warm in-process live server was **not measured**: this laptop cannot load the ML
stack (Windows App Control and 4 GB of GPU memory).

## 2. Memory and GPU

| run | peak RSS |
|---|---|
| Parser, 8 pages (v5) | **6,587 MB** |
| Parser, 1 page (batch v1) | 4,359 MB |
| Translation + reconstruction, 8 pages (v2) | 4,512 MB |
| Translation + reconstruction, 1 page (batch v1) | 2,159 MB |
| Translation smoke, 22 sentences | 2,756 MB |
| GPU memory | none: every run was CPU-only (`peak_gpu_mem_mb: null`) |

A single-process live server would need about 7–8 GB of RAM. The parser's peak grows with the number of pages per
process (4.4 GB for 1 page, 6.6 GB for 8).

## 3. Serving path (Docker stack, no inference)

Measured on this laptop (AMD Family 25, Windows 11, Docker Desktop):
- Images: `techdoc-api` 252 MB, `techdoc-web` 424 MB.
- Idle containers: api 60 MiB RAM, web 43 MiB RAM.
- Method: 10 uploads of a known page, each taken through to completion, plus result/asset/ZIP fetches through the web proxy.

| | before | after the optimization |
|---|---|---|
| upload → 202 (median) | 23 ms | 26 ms |
| upload → completed (median / p95) | **1,455 / 1,591 ms** | **621 / 914 ms** |
| GET result JSON (median) | 13 ms | 13 ms |
| GET asset (median) | 14 ms | — |
| GET ZIP, 297 KB (median) | 37 ms | 35 ms |

**Optimization (measured bottleneck only).** About 1 s of the 1.46 s was the worker's idle poll interval. The
upload handler now wakes the in-process worker (`Worker.wake()`), which cut the median by 57%.
- **Quality:** unchanged. The same provider and code path produce the same result files. pytest 122/122 and
  e2e 34/34 pass after the change.
- **Limit:** a separate worker container (`split-worker` profile) still polls every 1 s.

No other optimization was made. The model stages dominate (76–953 s against 0.6 s), and no change to them can be
measured without new Kaggle runs. Identical-image reuse already exists: a re-upload of a page with a result is
served from it, as the e2e tests show.

## 4. Failure and retry rates (all Kaggle submissions)

From `execution_state.json`:
- **Totals:** 16 recorded submissions, 10 verified.
- **5 failed:**
  - 2 × `code_error`: one bug, in the CONFIG cell that emitted raw JSON, hit both kernels of one submission.
  - 3 × `kaggle_secrets`: the HF_TOKEN secret was not attached or was mislabeled. That is a configuration issue,
    not transient.
- **1 stale:** translation v4, superseded while running.
- **0 transient** failures (network or quota), and **0** model failures (OOM, crash or timeout).
- **After the CONFIG-cell fix:** every parser, reconstruction, review and batch submission verified on its first
  attempt. Translation failed 3 times on the secret. The fix was translation v9, which reads the model from a
  private dataset and needs no secret; it verified on its first attempt.
- **Batch mode:** 1 run pair, 0 retries.
- **Fault injection:** the e2e fault-injection test confirms that a broken batch result fails visibly. It is never
  shown as a result.

## 5. Cost per 1,000 pages

### Free credits (what this MVP uses)
- **Kaggle CPU notebooks:** $0 marginal cost. The project's measured throughput is about 8 pages per 33 min parser
  run plus 20 min translation run.
- **Not sustainable unit economics:**
  - Kaggle's quotas are finite. The official session and quota limits were not readable, so they are unverified.
  - It is a batch and experimentation platform, not a production server (project rule and Kaggle's positioning).
  - Every run needs an operator to submit it.
  - Free capacity can change without notice.

### Paid compute (illustrative, not a forecast)
Assumptions:
- The per-page times measured on Kaggle above carry over unchanged. Speed on these machines is **not measured**.
- One page at a time on a fully busy machine.
- Not included: idle time, disk, egress and the about 5 min per-batch overhead.
- List prices are from `reports/HOSTING_FEASIBILITY.md`, read on 2026-12-04.

| case (measured s/page) | hours per 1,000 | AWS m7i.xlarge $0.2016/h | AWS r7i.large $0.1323/h | Hetzner CPX42 €0.0953/h | HF CPU Upgrade $0.03/h (+$9/month PRO) |
|---|---|---|---|---|---|
| synthetic median (124 s) | 34.4 | $6.94 | $4.56 | €3.28 | $1.03 |
| all-page median (213 s) | 59.2 | $11.93 | $7.83 | €5.64 | $1.78 |
| real-page mean (560 s) | 155.6 | $31.36 | $20.58 | €14.83 | $4.67 |
| worst page (953 s) | 264.6 | $53.34 | $35.00 | €25.21 | $7.94 |

- **Storage:** result directories are 242 KB–1.8 MB per page (median 336 KB), so about 0.5–2 GB per 1,000 pages
  with inputs. At B2's $6.95/TB-month that is about $0.01. Negligible.
- **Idle cost dominates at low volume.** An always-on CPU box with enough RAM costs $22–147/month at these rates
  before it translates a single page.
- **GPU:** no full-pipeline GPU run exists, so GPU cost per page is **not measured**. `HOSTING_FEASIBILITY.md` §5
  only shows a sensitivity range under an assumed speed-up.

## 6. What would change these numbers (not done in V1)
- Measure the pipeline on a Kaggle T4 GPU, which is free, to get a real GPU speed-up figure.
- Process several pages per batch run to amortize the about 5 min fixed cost.
- Profile the 7× parse-time spread on dense real pages, which is likely formula-recognition time per formula region.
