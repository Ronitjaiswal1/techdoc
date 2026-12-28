# Security and privacy review (Phase 7)

_Date: 2026-12-04. Scope: `src/techdoc_api`, `src/ml_engine`, `src/techdoc` (output rendering), `frontend/src`,
`automation/` (Kaggle and batch bridge), the Docker deployment, and all dependencies._

**Method:**
1. An independent read-only code review. A separate agent was given the code, not my conclusions. Its findings
   are below as M1–M3 and L1–L9.
2. Dependency audits: `pip-audit` 2.9.0 and `npm audit`.
3. A regression test for every fix in `tests/test_security.py`. Each was run, and where it applied the test was
   shown to fail without the fix.
4. Re-verification in the running Docker stack.

**Deployment assumption:** trusted local or private use. There are **no user accounts**, so the stack must not be
exposed publicly until real authentication is added (see §5). The compose file binds `127.0.0.1` only.

## 1. Result

| severity | found | fixed | accepted, with reason |
|---|---|---|---|
| blocker / high | 0 | — | — |
| medium | 3 | 3 | — |
| low | 9 | 8 | 1 (L9 inline-script CSP, §3) |
| dependency advisories (backend) | 69 in 3 packages | 69 (upgrades) | — |
| dependency advisories (ML, Kaggle-only) | 13 in transformers 4.53.2 | 1 mitigated by pinning (supply chain) | 12 (§2) |
| bug found during the review | 1 (WEBP batch key) | 1 | — |

Tests: pytest 122 passed and 2 skipped. The symlink test needs a privilege this Windows account lacks, and the
torch engine is not installed. e2e 34/34, `npm audit` 0, `pip-audit` on `requirements/api.txt`: no known
vulnerabilities.

## 2. Dependencies

| package | before | after | advisories closed | notes |
|---|---|---|---|---|
| starlette | 0.50.0 | 1.10.0 | 5, including host-header URL reconstruction, form `max_fields`, path validation and StaticFiles on Windows | required fastapi 0.128 → 0.165.1 |
| python-multipart | 0.0.22 | 0.0.34 | 5 (multipart DoS, querystring parsing, Content-Length bound) | |
| pillow | 11.3.0 | 13.0.0 | 59 | the recorded-model regression tests (crop sizes, OCR replay) still pass |
| fastapi | 0.128.0 | 0.165.1 | — | OpenAPI changes are cosmetic; frontend types regenerated |

- **Pins:** exact versions are in `requirements/api.txt`, which the Docker image uses. The `pyproject.toml` floors
  exclude the vulnerable versions, and the `api` extra now also lists sqlalchemy and alembic, which were missing.
- **Frontend:** `npm audit`: 0 vulnerabilities, production and dev.
- **ML stack** (runs only in private Kaggle notebooks): `transformers==4.53.2` has 13 advisories.
  - Every one needs an attacker-controlled checkpoint, conversion script, Trainer RNG file or remote model repo.
  - The pin cannot move: ≥ 4.54 breaks IndicTrans2's remote code (AUDIT.md, IndicTrans2#128).
  - Mitigations:
    - (a) Exactly one model is loaded, from a private Kaggle dataset snapshot of the reviewed commit.
    - (b) **New:** any Hub download is pinned to `revision=2cfd0a2…` (`techdoc/translation.py`), so a later push to
      the model repo cannot change the `trust_remote_code` code that runs.
    - (c) No training, no conversion scripts, no user-supplied models.
  - Residual risk is accepted for V1 and recorded in `reports/known_ml_limitations.md`.

## 3. Findings and fixes

| id | sev | finding | fix | test |
|---|---|---|---|---|
| M1 | med | `next start` and `next dev` bound every interface. The proxy adds the API key for anyone who reaches it. | Both scripts now bind `-H 127.0.0.1`, and compose publishes `127.0.0.1:3000` only. The proxy documents that the key authenticates the web server, not users. | Docker port check (`127.0.0.1:3000->3000`) |
| M2 | med | The proxy copied the client's `X-Forwarded-For`, and the API trusted its leftmost entry, so the rate limit could be bypassed. Each forged value also added a permanent limiter entry. | The proxy drops the client's XFF unless `TECHDOC_TRUST_FORWARDED=1` (behind an edge proxy that rewrites it). The API uses the rightmost hop that is not a trusted proxy. Limiter memory is bounded. | `test_forwarded_for_uses_rightmost_untrusted_hop`, `test_forged_leftmost_forwarded_for_does_not_reset_the_limit`, `test_rate_limiter_memory_is_bounded` |
| M3 | med | Upload size was only checked after Starlette had spooled the whole multipart body, so a multi-GB POST could fill the disk. | An ASGI `BodyLimit` middleware rejects on `Content-Length` before parsing, or counts streamed bytes when the header is absent (chunked). The web proxy also rejects on `Content-Length`. Both return 413. | `test_oversized_body_rejected_by_content_length`, `test_oversized_chunked_body_rejected_while_streaming`; Docker: 17 MB → 413 at the proxy |
| L1 | low | The API key comparison was not constant-time. | `hmac.compare_digest`. | `test_api_key_compare_and_docs_off_by_default` |
| L2 | low | `/ready` (unauthenticated) exposed the model directory, remote URL, document names and run path. Each call re-hashed outbox files and made an outbound request. `/api/docs` was always on. | `/ready` returns names and availability only, with `details` empty, cached for 10 s. Docs are off unless `TECHDOC_ENABLE_DOCS=1`. | `test_ready_exposes_no_paths_or_document_names`; Docker: `/api/docs` 404 |
| L3 | low | Client-visible errors included exception text, which can contain server paths, plus provider reasons. Provenance included the remote URL. | Errors show the exception type only and point to the server log, which keeps the details. `no_live_provider` lists the provider names tried. Provenance `source` is `"remote"`. | `test_inference_error_message_has_no_server_paths`, `test_no_provider_message_has_no_server_paths` |
| L4 | low (privacy) | PNG and JPEG uploads were stored byte-for-byte, so EXIF and GPS data went into the outbox and on to the Kaggle batch dataset. | Metadata is stripped losslessly before storing. JPEG APP1–13, APP15 and COM segments go; PNG `tEXt`, `zTXt`, `iTXt`, `eXIf` and `tIME` chunks go. Pixels are untouched, and a file without metadata keeps its exact bytes, so demo matching is unaffected. | `test_strip_metadata_is_lossless_and_removes_identifying_fields`, `test_uploaded_and_queued_files_carry_no_metadata` |
| L5 | low | The Markdown export carried OCR and translated text in raw, so HTML, links and remote images became live in Markdown viewers. | `md_escape` neutralizes `&`, `<`, `[` and `]` outside math spans. Math is kept byte-for-byte. | `test_markdown_escapes_markup_but_keeps_math` |
| L6 | low | KaTeX had no `maxSize`, so huge `\rule` or `\kern` boxes were possible, and the exported HTML had no `maxExpand`. | `maxSize: 20, maxExpand: 500` in both the app and the exported HTML. `trust: false` was already set. | `test_exported_html_bounds_katex` |
| L7 | low | Result asset paths were unconstrained strings. Absolute paths passed the missing-asset check, though serving was already confined. | The schema requires relative paths: no leading `/` or drive letter, no backslash, no `..`. | `test_schema_rejects_asset_paths_outside_result` (5 cases) |
| L8 | low | Batch import used `copytree`, which follows symlinks, so a link in a run's output would copy its target into the result and ZIP. | `copy_result_tree` refuses any symlink and copies with `symlinks=True`. | `test_import_refuses_symlinks` (skipped here: creating a symlink needs Developer Mode on this account) |
| L9 | low | The production CSP allows `'unsafe-inline'` scripts, for the Next.js bootstrap. | **Accepted for V1.** The only HTML sinks are KaTeX output (`trust:false`) and a constant theme script. All OCR and translated text goes through React escaping, and there is no user-to-user content. A nonce-based CSP through Next middleware is listed as future work. | — |
| bug | — | **WEBP uploads could never be released by a batch import.** The task hash was taken from the WEBP bytes, but the stored and queued file is the PNG conversion, and the import matches by the queued file's hash. | The task hash is now the SHA-256 of the stored bytes. | `test_webp_upload_can_be_released_by_a_batch_import`, which fails without the fix: the task stays `queued` |

Info items from the review, also handled:
- The Docker build context is an allow-list (`.dockerignore`: `**` and then `!requirements/api.txt !src/** !configs/**`),
  so credentials, `runs/` and `var/` cannot enter an image.
- `frontend/.dockerignore` excludes `.env*`.
- `execution_state.json` (committed) contains the Kaggle username and kernel slugs, but no secrets. It is acceptable
  in a private repository; remove it before any public release.
- The exported HTML's CSP allows the whole `cdn.jsdelivr.net` origin, with SRI on both KaTeX files. Vendoring KaTeX
  for offline export is future work.

## 4. Checklist (the brief's twelve areas)

| area | state | evidence |
|---|---|---|
| Secrets | OK | None hardcoded. `.gitignore` covers `.env`, `kaggle.json`, `access_token.txt`, `var/` and `runs/`. HF_TOKEN lives only as a Kaggle Secret, and the API-pushed kernels need none. `TECHDOC_API_KEY` stays server-side. |
| Logs | OK | Logs carry task ids and exception traces, never file contents, filenames or keys (`worker.py`). Error details go to logs, not to clients (L3). |
| Uploads | OK | Magic-byte sniffing (PNG, JPEG, WEBP), size limit before parsing (M3), pixel cap plus `DecompressionBombError`, minimum side, `verify()`, metadata stripping (L4). |
| Executable file types | OK | Only three raster formats are accepted, and an upload is never executed or served back with an executable type. Assets are served with an explicit image MIME type, `nosniff` and CSP `sandbox`. |
| Storage paths | OK | Uploads are stored as `uuid4` plus a fixed extension. Ids are regex-checked (`^[0-9a-f]{32}$`). Result reads are confined with `resolve()` and `is_relative_to`. Batch keys must equal waiting 32-hex keys from the DB, and the import label is slugified. |
| LaTeX safety | OK | KaTeX 0.19.1 (≥ 0.18.2, GHSA-238p-pmpm-9mq7) with `trust:false`, `maxExpand`, `maxSize` and `throwOnError` plus a visible fallback. |
| HTML sanitization | OK | Exported HTML `html.escape`s every text field, and math goes through `data-latex` attributes. React escaping applies in the app. The only `dangerouslySetInnerHTML` inputs are KaTeX output and a constant. Markdown is escaped (L5). Downloads are attachments with CSP `sandbox`. |
| OCR injection | OK | The models are OCR and NMT only, with no LLM and no tools. OCR text is never used as a path, URL, command or instruction, only rendered, escaped. |
| API access | OK for private use | Optional shared key compared in constant time (L1). There is no task enumeration endpoint, and task ids are 128-bit capabilities. DELETE refuses running tasks. CORS is off by default and `*` is rejected. Rate limit (M2). Docs are off by default (L2). |
| Private documents | OK | Data is retained 7 days by default (`TECHDOC_RETENTION_DAYS`), and delete and cancel remove the batch copies. Batch export sends only the page image, named by content hash, to a **private** Kaggle dataset, with metadata stripped (L4). The UI states this before queueing. |
| Dependency vulnerabilities | OK (backend, frontend) / accepted (Kaggle ML) | §2 |
| Production debug settings | OK | FastAPI `debug` off, no stack traces in responses (generic 500 handler), Next `unsafe-eval` dev-only, `poweredByHeader: false`, docs off. |

Container hardening (docker-compose.yml):
- non-root users (uid 10001 and `node`)
- `read_only: true` root filesystems, with tmpfs for `/tmp`
- `cap_drop: [ALL]` and `no-new-privileges`
- the API port is not published
- the web port is bound to `127.0.0.1`

The Debian base images were **not scanned** for OS CVEs: no scanner is installed and Docker Scout needs a login.
That is listed as unverified.

## 5. Before any public or multi-user deployment (not done; needs your approval)
1. Real authentication in front of the web app: an SSO or OAuth reverse proxy, or app accounts. Per-user ownership
   of tasks would replace capability ids.
2. TLS at an edge proxy that overwrites `X-Forwarded-For`, then set `TECHDOC_TRUST_FORWARDED=1` and
   `TECHDOC_TRUSTED_PROXIES`.
3. A nonce-based CSP (L9). Vendor KaTeX for exported HTML.
4. An OS image scan in CI.
5. A privacy notice and data-processing terms covering the Kaggle batch path: Kaggle's terms apply to data in
   private datasets.

## Addendum 2026-12-29: unpatched Pillow advisory

- **Advisory:** GHSA-rr9w-vmjp-9cg9 (moderate), published 2026-12-22. "ImageMath integer division and modulo can trigger a hardware exception". It affects every Pillow version up to 13.0.0, and **no patched release exists yet**.
- **Exposure:** none. techdoc never imports or calls `PIL.ImageMath`; this was checked with a grep of `src/`, `automation/`, `scripts/`, `tests/` and `finetune/`.
- **Action:** CI runs `pip-audit --ignore-vuln GHSA-rr9w-vmjp-9cg9` for this one ID only. Any other advisory still fails the build. Upgrade Pillow and remove the ignore once a fix ships.
