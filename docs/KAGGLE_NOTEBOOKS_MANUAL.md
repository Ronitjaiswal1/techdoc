# Manual Kaggle notebook run (original package instructions)

> Kept for reference from the first version of this README. The automated path is
> `python automation/orchestrator.py --all` (see README.md). Version numbers below are those of the original
> package; the **current pins are in CLAUDE.md / AUDIT.md** (paddleocr[doc-parser] 3.8.0, paddlepaddle 3.2.2,
> transformers 4.53.2). API-pushed kernels read the model from a private dataset and need no HF token.

## Run order
A (01 parser) and B (02 translation smoke) can run independently. C (03 MVP) consumes A's saved output; B is a quality gate, not a file dependency. D (04 review) consumes C. No training, paid API, database or frontend hosting needed.

## Setup, click by click
1. Extract this package on your computer. Sign into https://www.kaggle.com/ and verify your account/phone if required for Internet or accelerators.
2. Sign into https://huggingface.co/ and open https://huggingface.co/ai4bharat/indictrans2-en-indic-dist-200M . Accept the checkpoint access conditions. Create a read token at https://huggingface.co/settings/tokens (fine-grained token must allow gated public repositories). Do not paste it into notebook code or publish it.
3. In Kaggle create a notebook and use File > Import Notebook (or the equivalent upload/import control) to import 01_document_parser.ipynb. Set notebook visibility private and Internet On in Settings. Start with CPU (Accelerator None) or select GPU T4 and set USE_GPU=True in first cell. On CPU the large formula model can be slow; QUALITY=False is a lighter alternative. Run cells from top to bottom. If the install changes already loaded libraries, restart the session kernel and run the remaining cells; do not install both Paddle CPU and GPU wheels into the same session.
4. The parser generates its own original synthetic page by default. To use a real image, create a private Kaggle dataset with your PNG/JPG/WEBP, attach it using Add Input, copy its exact /kaggle/input/... path into IMAGE_PATH in the sample cell. Use an upright clean image; no auto-rotation/deskew beyond EXIF normalization. Run the parser. Inspect layout overlay, block labels, equations and crops against the original. Save Version > Save & Run All (commit) with output enabled. Wait for the run to finish in Kaggle; check the Output tab for parsed/parsed.json, parsed/assets, parsed/original.png and parsed.zip. If output folders are not exposed, download parsed.zip, extract locally, upload the extracted parsed directory contents as a private Kaggle dataset and attach that instead.
5. In parallel import 02_translation_smoke.ipynb into a new private notebook. Internet On, Accelerator T4 if available (CPU works more slowly). In Add-ons > Secrets create HF_TOKEN, paste the read token, enable access for this notebook. Review the official model's custom Python code before using trust_remote_code. Run all cells and inspect four examples, especially inline math and numbers. Save output if desired. If quota or concurrency prevents two sessions, use CPU for A and GPU for B, or run sequentially; never bypass Kaggle limits.
6. Import 03_mvp_reconstruction.ipynb into a separate private notebook. Internet On, T4 or CPU. Grant access to HF_TOKEN. Add Input > Notebook Output and select the completed version of 01 (or the private extracted dataset). The notebook finds parsed.json recursively; if multiple matches exist set PARSED_DIR to the exact containing folder. Run all. B's files are not needed. Inspect warnings and the Markdown preview. Save Version and check Output. Download mvp.zip, extract it, open document.html in a browser (Internet needed for KaTeX CDN); result.json and document.md are also included. Keep assets alongside them. No CDN is needed for JSON or crops.
7. Import 04_quality_review.ipynb, CPU, Internet not required. Attach 03 output. Run all. Download review_template.json, fill reference_english for text, reference_latex for equations, Hindi adequacy (1–5), figure_correct (true/false), leaving irrelevant fields null. Upload filled file as private dataset, set REVIEW_PATH to its exact path and rerun. Compare the full original page for omitted regions and wrong reading order; the block-only metrics cannot detect missing blocks. Never label synthetic or unreviewed predictions as verified accuracy.

## Troubleshooting
- HF 401/403: accept access on same account as token, allow gated repo read, enable secret in each notebook.
- No GPU: CPU is supported; use lighter parser profile if needed. GPU wheel is CUDA 11.8; verify driver compatibility via nvidia-smi. On a wheel/install error consult https://www.paddleocr.ai/v3.3.0/en/quick_start.html and start a fresh session.
- Model download error: enable Internet, check official hosts availability, retry. First run includes model downloads; init times are separate.
- Unexpected parser result schema: inspect raw.json; pinned PaddleOCR version is 3.3.0 but indirect dependencies may vary. Do not substitute guessed block coordinates.
- Translation output has warnings: inspect original crop; placeholder fallback trades fluency for preservation. No automatic claim of correctness.
- Out of memory: QUALITY=False, CPU, or restart fresh session. Do not combine Paddle and Torch GPU runtimes unnecessarily.
- A output not found: commit A, attach notebook output, inspect /kaggle/input tree; exact parsed.json and assets directory must be adjacent.

## MVP quality gate
Use 5–10 representative pages manually (single-column, two-column, dense equations, charts, exam sheet). One page per run. Review all math and numbers, graph bounds, no missing sections, Hindi technical meaning, and order. Target CER <=3% on clean pages and 100% preservation of *recognized and protected* math; do not claim these are achieved. Record full page recall separately. Expand to 20–30 held-out pages before pilot.

## Known limitations
- Integrated parser uses its supported default layout, not a forced PP-DocLayoutV2. Server models are a starting point, not guaranteed best for English. Separate stage timing unavailable: layout_sec/ocr_sec/math_ocr_sec are null; parse_combined_sec is measured. Total is sum of stage execution, excluding startup, transfer, queue and downloads.
- Inline math protection only applies to expressions already emitted with math delimiters; plain unrecognized variables may be mistranslated. Standalone inline regions are flagged. Figure/table detection can miss content; tables are not semantically translated. No glossary enforcement, no automatic fallback model, no full API or batch processing yet.
- Output status completed means no detected processing warnings, not guaranteed content correctness. Math braces check is not a full LaTeX or semantic validator. KaTeX has limited macro support. HTML uses third-party CDN assets; for private deployment vendor assets locally and add CSP.
- Model weights/dependencies have not been downloaded or run in this authoring environment. Notebook syntax and mocked handoff are checked; actual Kaggle integration and performance must be verified. No guaranteed accuracy or zero operating cost in production.

## Official docs
- https://www.paddleocr.ai/v3.3.0/en/quick_start.html
- https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/PP-StructureV3.html
- https://huggingface.co/ai4bharat/indictrans2-en-indic-dist-200M
