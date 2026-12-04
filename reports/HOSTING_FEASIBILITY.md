# Hosting feasibility (research only)

Status: desk research, no accounts created, nothing deployed, $0 spent.
All pages were read on **2026-12-04** unless noted. "Unverified" means the official page did not state it or
could not be read; nothing below is guessed. Prices are list prices excluding tax and can change at any time.
Recheck before acting.

App profile: Next.js 16 frontend that proxies `/api/v1/*` to a FastAPI backend. The backend uses SQLite on local
disk, keeps uploads/results on local disk and runs an in-process worker thread. It needs about 150 MB RAM
without ML. Optional ML (PP-StructureV3 + IndicTrans2-200M) measured on Kaggle CPU takes 76-953 s/page with a
parser peak of about 6.6 GB RAM plus about 1 GB for the translation model.

## 1. Frontend free tiers

| Provider / plan | Key free limits (per month unless noted) | Commercial use on free tier | Next.js 16 server + `/api/v1` proxy |
|---|---|---|---|
| Vercel Hobby | 100 GB Fast Data Transfer, 1M function invocations, 1M CDN requests, 4 CPU-h Active CPU, 360 GB-h memory; functions max 300 s, 2 GB / 1 vCPU; request body limit 4.5 MB; cannot buy extra usage; if a limit is exceeded you may wait 30 days [V1][V2][V3] | **No.** Terms s.4: "You shall only use the Services under a Hobby plan for your personal or non-commercial use." The terms don't define "commercial" (terms last updated 2026-10-19) [V4] | Native. External rewrites act as a reverse proxy. Since 2026-04-06, new projects **cache upstream responses by default** if the backend sends cache headers, so the API must send `Cache-Control: private, no-store` [V5] |
| Netlify Free | 300 credits/month hard cap, no recharge. 1 GB bandwidth = 20 credits, 1 GB-h compute = 10, a production deploy = 15 (about 15 GB bandwidth *or* 20 deploys) [N1][N2] | Pricing page and Terms of Use don't say; the Self-Serve agreement wasn't reviewed (unverified) [N1][N3] | OpenNext adapter supports Next.js 13.5+, SSR and rewrites. Node middleware: no filesystem or C++ addons. External-URL rewrites aren't mentioned (unverified) [N4] |
| Cloudflare Workers Free (Pages is static-first) | 100k requests/day, **10 ms CPU per request**, 128 MB memory, Worker 3 MiB compressed on Free; Pages: 500 builds/month, 20k files, 25 MiB per asset [C1][C2][C3] | No non-commercial clause found. The Self-Serve agreement s.2.6 covers "Free Services" without restricting them to non-commercial use (last updated 2025-09-12) [C4] | Via `@opennextjs/cloudflare` (Next.js 16 supported; Node middleware / `proxy.ts` experimental) or vinext. The 3 MiB and 10 ms CPU limits are tight for a Next.js server bundle (fit is unverified) [C3][C5] |
| Render Free web service / static site | Free web service: 512 MB, 0.1 CPU, spins down after 15 min idle, about 1 min cold start, 750 instance-h per workspace. Static sites are free but count against bandwidth/pipeline allowances [R1] | Not addressed in the free-tier doc ("not meant for production"). Terms page didn't render (unverified) [R1] | A Node server (`output: "standalone"`) runs as a normal web service; any rewrite works because it's a real process [R1] |

Takeaway: Vercel Hobby is technically the smoothest option but its terms rule out a commercial product. Render and
Netlify have no verified non-commercial clause. Cloudflare's free terms are permissive, but its runtime limits
are tight for Next.js SSR.

## 2. Backend free tiers (FastAPI container, ~150 MB RAM, no ML)

| Provider | Free RAM / CPU | Sleep / cold start | Persistent disk (SQLite) | Card needed | Commercial terms |
|---|---|---|---|---|---|
| Render Free web | 512 MB / 0.1 CPU | Spins down after 15 min idle, about 1 min to wake; 750 h/month per workspace [R1] | **No.** Filesystem is wiped on redeploy, restart or spin-down [R1] | Not stated as required [R1] | "Not meant for production"; ToS unverified |
| Fly.io Free plan | Credit-based: $1 credit without a card; $5/month usage once a card is added; up to 3 Machines. shared-1x 512 MB lists at $3.69/month [F1] | Machines can auto-stop; billed per second while running [F1] | Volumes $0.15/GB-month (paid from credit) [F1] | Contradictory: "$1 of credit with no credit card" vs "All organizations ... require a credit card on file" [F1] | Unverified |
| Koyeb Free Instance | 512 MB / 0.1 vCPU / 2 GB SSD; one per org; Frankfurt or Washington D.C. only [K1] | Scales to zero after 1 h without traffic [K1] | **No.** Volumes aren't supported on Free [K1] | Unverified | Unverified |
| Railway | Trial: one-time $5, expires in 30 days, 1 GB RAM per service. Free plan afterwards: $5/month usage, 1 vCPU / 0.5 GB per service [RW1] | Not stated | Volumes exist, but trial volumes are deleted 30 days after credits expire [RW1] | Not required [RW1] | Unverified |
| Google Cloud Run | Free tier: 180k vCPU-s, 360k GiB-s, 2M requests/month (request-based billing) [G1] | Scales to zero; CPU only during requests unless instance-based billing [G2] | **No.** "In-memory file system ... doesn't persist when the instance stops" [G2] | Billing account required; trial needs a card [G1] | Normal GCP terms (not reviewed) |
| Hugging Face Spaces (CPU Basic) | 2 vCPU / 16 GB / 50 GB disk, $0/h [H1][H2] | Sleeps after 48 h idle; a visitor restarts it [H2] | **No.** Disk is "not persistent" [H1] | **Creating a Docker or Gradio Space now requires a paid plan** (PRO $9/month); only Static Spaces are free [H1][H3] | HF terms not reviewed (unverified) |
| Oracle Cloud Always Free | A1 Arm: 2 OCPU / **12 GB** total (1,500 OCPU-h + 9,000 GB-h); 2x AMD E2.1.Micro (1 GB); in home region only [O1] | Always on, but **idle reclamation**: an instance is idle if CPU p95, network and (A1) memory are all below 20% over 7 days [O1] | **Yes.** 200 GB block + boot volume total [O1] | "most users need a mobile phone number and a credit card" [O2] | Unverified (oracle.com/cloud/free returned 403) |

Note: older sources cite 4 OCPU / 24 GB for Oracle A1. The current official page states 2 OCPU / 12 GB [O1].

Takeaway: only Oracle Always Free gives a real persistent disk at $0. Every other $0 backend option has an
ephemeral disk and/or sleeps, which conflicts with SQLite plus local-disk storage plus an in-process worker.

## 3. Can any free tier run the ML live (~7-8 GB RAM, CPU)?

| Option | RAM fit | Blocking issues | Demo? | Production? |
|---|---|---|---|---|
| HF Spaces CPU Basic (16 GB) | Yes on paper | Not free any more for Docker/Gradio Spaces (PRO $9/month needed) [H1]; 2 vCPU makes 76-953 s/page likely slower (unmeasured); sleeps after 48 h; non-persistent disk; private Spaces are possible [H1][H2] | Only with PRO ($9/month), so **not $0** | No |
| HF Spaces CPU Upgrade (8 vCPU / 32 GB, $0.03/h, ~$22/month) | Yes | Paid. Private Space possible; custom sleep time; disk still not persistent [H2][H3] | Yes (paid) | Possibly, as a small private service, if the data-handling terms are acceptable (unverified) |
| Oracle Always Free A1 (12 GB Arm) | Yes, tight (6.6 + 1 GB + OS) | Arm: PyPI has `paddlepaddle-3.2.2-cp312/cp313-manylinux2014_aarch64` wheels [P1], but the official pip guide documents only x86_64 [P2]. PaddleOCR/PP-StructureV3 and IndicTrans2 deps on aarch64 are **untested here**. Idle reclamation targets an idle inference box [O1]. Card needed [O2]; capacity availability unverified | Plausible $0 demo, high setup risk | Not without a paid tenancy |
| Google Colab (free) | Varies | Interactive only: "Colab prioritizes interactive compute". Without compute units, "bypassing the notebook UI to interact primarily via a web UI" and remote control (SSH) are disallowed; max 12 h; idle timeouts [CL1] | No (not a server) | No |
| Kaggle notebooks | OK (already used) | Batch jobs only, by project rule. Official session/quota limits couldn't be read (docs page renders client-side), so they are **unverified** | Yes as an offline batch backend | No |
| Render / Koyeb / Cloud Run / Railway free | No (0.5-1 GB) | RAM | No | No |

## 4. Free PostgreSQL and object storage

| Service | Free limits | Gotchas |
|---|---|---|
| Neon Free | 100 projects; 1 GB storage per project (20 GB total); 100 CU-h per project per month; up to 2 CU (8 GB); 5 GB transfer per project; no card [NE1] | Scales to zero after 5 min (can't be disabled); cold-start latency on first query |
| Supabase Free | 500 MB DB; 1 GB file storage; 5 GB egress (+5 GB cached); 50 MB max upload; 2 active projects [S1] | **Projects pause after 7 days of inactivity** [S1]; card requirement unverified |
| Render Free Postgres | 1 GB; one per workspace; no backups [R1] | **Expires 30 days after creation**, then a 14-day grace period, then data deleted [R1] |
| Cloudflare R2 | 10 GB-month, 1M Class A, 10M Class B ops/month; egress free; $0.015/GB-month beyond that [C6] | Whether a payment method is required to enable R2 is unverified |
| Backblaze B2 | First 10 GB free; $6.95/TB-month; free egress up to 3x average storage, then $0.01/GB [B1] | Card requirement unverified |
| Supabase Storage | 1 GB (within Free plan), 50 MB per file [S1] | Pausing applies to the whole project |
| Oracle Object Storage (Always Free) | 20 GB combined (after trial), 50k API requests/month [O1] | Home-region and tenancy rules |

Note: PostgreSQL support in the backend is untested. Moving off SQLite adds migration risk.

## 5. Illustrative paid prices and cost per 1,000 pages

On-demand list prices (USD/h unless marked; Linux; region noted):

| Instance | vCPU / RAM | $/h | Source |
|---|---|---|---|
| AWS m7i.large (us-east-1) | 2 / 8 GiB (tight for 6.6 GB + 1 GB) | 0.1008 | [A1] |
| AWS r7i.large (us-east-1) | 2 / 16 GiB | 0.1323 | [A1] |
| AWS m7i.xlarge (us-east-1) | 4 / 16 GiB | 0.2016 | [A1] |
| Hetzner CPX42 (EU; NBG1 €69.99/month cap) | 8 / 16 GB | €0.0953 | [HZ1] (page showed "currently unavailable" on Create buttons) |
| Koyeb eco-2xlarge | 8 / 16 GB | 0.1152 | [K1] |
| HF Spaces CPU Upgrade (+ PRO $9/month) | 8 / 32 GB | 0.03 | [H2][H3] |
| GCP e2-standard-2/-4, GCP T4 | — | **unverified** (pricing pages render client-side; no figure captured) | — |
| AWS g4dn.xlarge (T4) | 4 / 16 GiB | 0.526 | [A1] |
| AWS g6.xlarge (L4) | 4 / 16 GiB | 0.8048 | [A1] |
| HF Spaces Nvidia T4 small | 4 / 15 GB | 0.40 | [H2][H3] |
| RunPod L4 (Community / Secure) | — | 0.44 / 0.69 | [RP1] (no T4 listed) |
| Koyeb L4 | 6 / 32 GB | 0.70 | [K2] |
| Lambda cheapest single GPU (Quadro RTX 6000) | 14 / 46 GiB | 0.69 | [L1] (no T4/L4 listed) |

CPU cost per 1,000 pages. **Illustrative.** Assumes one page at a time, the VM 100% busy, and Kaggle-measured
per-page times carried over unchanged. Speed on these VMs is **not measured**; fewer or slower vCPUs could be
slower. Excludes disk, egress and idle time. Hours per 1,000 pages: 76 s → 21.11 h; 250 s → 69.44 h; 953 s → 264.72 h.

| Instance | $/h | 76 s (best) | ~250 s (typical) | 953 s (worst) | Always-on 730 h/month |
|---|---|---|---|---|---|
| AWS m7i.large | 0.1008 | $2.13 | $7.00 | $26.68 | $73.58 |
| AWS r7i.large | 0.1323 | $2.79 | $9.19 | $35.02 | $96.58 |
| AWS m7i.xlarge | 0.2016 | $4.26 | $14.00 | $53.37 | $147.17 |
| Hetzner CPX42 | €0.0953 | €2.01 | €6.62 | €25.23 | €69.99 (monthly cap) |
| Koyeb eco-2xlarge | 0.1152 | $2.43 | $8.00 | $30.50 | $84.10 |
| HF CPU Upgrade | 0.03 | $0.63 | $2.08 | $7.94 | $21.90 + $9 PRO |

GPU. **Speed-up is NOT measured in this project.** The figures below are purely an assumption range (3x / 10x /
30x faster than the 250 s CPU typical case) to show sensitivity, not a forecast:

| GPU | $/h | 3x (23.1 h) | 10x (6.9 h) | 30x (2.3 h) |
|---|---|---|---|---|
| AWS g4dn.xlarge T4 | 0.526 | $12.18 | $3.65 | $1.22 |
| AWS g6.xlarge L4 | 0.8048 | $18.63 | $5.59 | $1.86 |
| HF Spaces T4 small | 0.40 | $9.26 | $2.78 | $0.93 |
| RunPod L4 Community | 0.44 | $10.19 | $3.06 | $1.02 |

At low volume, idle time dominates: an always-on GPU costs $290-590/month at these rates. A GPU only pays off with
scale-to-zero/batching or high volume.

## 6. Recommendation

**(a) Honest $0 demo (label it "demo; translations precomputed via offline batch").**
- Frontend: Render static/web free or Netlify Free (no verified non-commercial clause). Use Vercel Hobby only if
  the demo is clearly personal/non-commercial [V4].
- Backend: Render Free or Koyeb Free in **demo/batch mode**, serving read-only, pre-computed results bundled in
  the image (so wipes don't matter). No live ML, and no uploads of private documents.
- Inference stays on private Kaggle batch jobs, run by the orchestrator, never exposed as a server.
- Alternative with a real disk: Oracle Always Free (12 GB A1, 200 GB block storage). It needs a card for
  verification, has an Arm build risk and idle-reclamation risk, so treat it as an experiment rather than a
  plan [O1][O2].

**(b) Minimal private live-inference setup (paid, needs owner approval).**
- Cheapest verified: HF Space on CPU Upgrade (8 vCPU / 32 GB) as a **private** Space at $0.03/h plus PRO
  $9/month, about $31/month always-on, or less with a sleep timer [H2][H3]. The disk isn't persistent, so results
  must go to external storage (R2/B2 within free tiers). HF data-handling terms must be reviewed for private
  documents (unverified).
- Simplest conventional option: one 16 GB VM (Hetzner CPX42 about €70/month cap, or AWS r7i.large about
  $97/month + EBS) running frontend, backend, SQLite and the worker on one persistent disk. You can also start
  the VM only for batch windows and pay per hour (about $7-35 per 1,000 pages on CPU, illustrative).
- GPU only after measuring the real speed-up on a short paid trial run.

**(c) Risks.**
- Sleeping or scale-to-zero services (Render 15 min, Koyeb 1 h, HF 48 h, Cloud Run) kill the in-process worker
  thread mid-job. Queued or running jobs are lost unless job state is persisted and resumed on start.
- Ephemeral disks (Render, Koyeb, Cloud Run in-memory, HF Spaces) silently wipe SQLite, uploads and results on
  restart, redeploy or sleep. Cloud Run's in-memory filesystem also eats RAM.
- Free managed databases expire or pause: Render Postgres deleted after 30 + 14 days; Supabase pauses after
  7 days; Neon cold starts after 5 min.
- Terms: Vercel Hobby is non-commercial only; Render says free tier is not for production; Colab bans web-UI
  serving on free tier; Kaggle is batch-only by project rule; Oracle reclaims idle instances. Several providers'
  commercial-use terms are **unverified**.
- Privacy: any public URL plus an upload endpoint means private documents leave the owner's control. Vercel's
  new-project default of caching external-rewrite responses could cache API output, so send `no-store`.
  Kaggle/HF/Colab are third-party processors; review their terms before sending private documents.
- Price and plan churn: HF moved Docker Spaces behind PRO, Oracle A1 is now 12 GB, and Hetzner showed
  "unavailable". Recheck every figure before committing.

## Sources (all read 2026-12-04)

- [V1] https://vercel.com/docs/plans/hobby · [V2] https://vercel.com/docs/limits/fair-use-guidelines · [V3] https://vercel.com/docs/functions/limitations
- [V4] https://vercel.com/legal/terms (s.4 Hobby) · [V5] https://vercel.com/docs/rewrites
- [N1] https://www.netlify.com/pricing/ · [N2] https://docs.netlify.com/manage/accounts-and-billing/billing/billing-for-credit-based-plans/credit-based-pricing-plans/
- [N3] https://www.netlify.com/legal/terms-of-use/ · [N4] https://docs.netlify.com/build/frameworks/framework-setup-guides/nextjs/overview/
- [C1] https://developers.cloudflare.com/workers/platform/limits/ · [C2] https://developers.cloudflare.com/pages/platform/limits/
- [C3] https://opennext.js.org/cloudflare · [C4] https://www.cloudflare.com/terms/ · [C5] https://developers.cloudflare.com/workers/framework-guides/web-apps/nextjs/
- [C6] https://developers.cloudflare.com/r2/pricing/
- [R1] https://render.com/docs/free · [R2] https://render.com/pricing (paid: 2c-16g $200/month, disk $0.25/GB-month)
- [F1] https://docs.fly.io/about/pricing
- [K1] https://www.koyeb.com/docs/reference/instances · [K2] https://www.koyeb.com/pricing
- [RW1] https://docs.railway.com/reference/pricing/free-trial
- [G1] https://docs.cloud.google.com/free/docs/free-cloud-features · [G2] https://docs.cloud.google.com/run/docs/container-contract
- [H1] https://huggingface.co/docs/hub/spaces-overview · [H2] https://huggingface.co/docs/hub/spaces-gpus · [H3] https://huggingface.co/pricing
- [O1] https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm · [O2] https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm
- [P1] https://pypi.org/project/paddlepaddle/3.2.2/#files · [P2] https://www.paddlepaddle.org.cn/documentation/docs/en/install/pip/linux-pip_en.html
- [CL1] https://research.google.com/colaboratory/faq.html
- [NE1] https://neon.com/pricing · [S1] https://supabase.com/pricing · [B1] https://www.backblaze.com/cloud-storage/pricing
- [A1] AWS EC2 on-demand price data behind https://aws.amazon.com/ec2/pricing/on-demand/ (US East N. Virginia, Linux; file published 2026-12-03T19:01Z)
- [HZ1] https://www.hetzner.com/cloud/regular-performance/ · [RP1] https://www.runpod.io/pricing · [L1] https://lambda.com/pricing
- Unverified: Kaggle notebook limits (https://www.kaggle.com/docs/notebooks rendered no content); GCP VM/GPU prices
  (https://cloud.google.com/compute/vm-instance-pricing, /gpus-pricing rendered no price data); Render ToS.
