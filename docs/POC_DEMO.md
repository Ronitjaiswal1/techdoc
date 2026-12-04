# POC demo runbook (free: local Docker + Kaggle T4 GPU)

Everything here is free. The app runs in Docker on this laptop, and the models run in **private Kaggle notebooks
on the free T4 GPU**. Local model inference is not possible on this laptop: Windows App Control blocks the ML stack,
the GPU has only 4 GB, and project rules forbid it.

Honest framing for the audience: *"The models (PaddleOCR PP-StructureV3 and IndicTrans2) ran on these exact pages
on a Kaggle GPU. The app imported the results. That's batch inference, and the screen says so. It isn't a live
server, because a live server needs a paid machine with about 8 GB of RAM."*

## Before the demo (15–20 min, once)

1. Start the app with demo results off and data on the host (`.env`, git-ignored):
   ```
   TECHDOC_DATA=./var/docker-data
   TECHDOC_DEMO_RUN=./var/empty-demo
   ```
   ```bash
   docker compose up -d        # http://127.0.0.1:3000
   ```
2. Upload every page you plan to show (UI, or curl as below). Each is queued with "Waiting for batch run".
3. Process them all in one GPU run:
   ```bash
   export PYTHONPATH=src TECHDOC_DATA_DIR=var/docker-data TECHDOC_BATCH_QUEUE=1
   var/venv-api/Scripts/python automation/batch_bridge.py run
   ```
   The bridge runs the tests, then uploads the pages to the private inbox dataset. It runs
   `techdoc-11-batch-parser` and `techdoc-13-batch-reconstruction` on a T4, then imports the results. The
   waiting tasks complete on their own.
4. Open each page once to check it. Note which warnings appear, so you can explain them.

After this, every pre-processed page (including the "Try a sample page" buttons) opens in under a second when
uploaded again, labelled **Batch inference**.

## During the demo

1. **Landing → upload a pre-processed page.** It opens immediately. Show:
   - the side-by-side view, clicking a region to jump to its block, and the Hindi or bilingual toggle;
   - KaTeX equations, and the figure crops;
   - the quality review (warnings, formula crops, models and operating mode);
   - the exports: JSON, Markdown, HTML and ZIP.
2. **Optional: a brand-new page.** Upload it and show the "Queued for batch inference" screen with its privacy
   note. Then run the bridge command above; the page appears when the run is imported. Use the measured duration
   below to decide whether to run it live or show it at the end.
3. **Limitations to state:**
   - Hindi fluency is not yet measured by human reviewers.
   - Inline single-letter math can be missed.
   - "Completed" means no detected problem, not guaranteed correct.

## Measured turnaround

(filled in from the GPU run; see §"GPU run" in reports/PERFORMANCE_REPORT.md)
