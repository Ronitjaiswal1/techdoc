import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";

/** Server-side helpers for e2e: the same data directory and CLI the operator uses. */
export const ROOT = path.resolve(__dirname, "..", "..");
export const DATA = path.join(ROOT, "var", "e2e");
export const DEAD_BASE = "http://127.0.0.1:3101";

export const batchKey = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex").slice(0, 32);

const py = process.env.TECHDOC_PYTHON;
const PYTHON = py ? (/[\\/]/.test(py) ? path.resolve(py) : py) : "python";

/** `python -m techdoc_api.batch import` against the e2e backend's data directory. */
export function batchImport(runOutput: string, label: string): { keys: string[]; released_tasks: number } {
  const out = execFileSync(PYTHON, ["-m", "techdoc_api.batch", "import", runOutput, "--label", label], {
    cwd: ROOT,
    env: { ...process.env, PYTHONPATH: path.join(ROOT, "src"), TECHDOC_DATA_DIR: DATA, TECHDOC_BATCH_QUEUE: "1" },
    encoding: "utf8",
  });
  return JSON.parse(out);
}

/** Fault injection: a "batch run output" whose result for `key` is not schema-valid. */
export function brokenRunOutput(key: string): string {
  const dir = path.join(DATA, "fault-injection", "mvp", key);
  rmSync(path.dirname(path.dirname(dir)), { recursive: true, force: true });
  mkdirSync(dir, { recursive: true });
  writeFileSync(path.join(dir, "result.json"), JSON.stringify({ task_id: key, blocks: "not a list" }));
  return path.dirname(path.dirname(dir));
}

/** Output directory of the newest verified Kaggle batch_reconstruction run, if one was collected. */
export function latestBatchRun(): { dir: string; version: string } | null {
  const base = path.join(ROOT, "runs", "batch_reconstruction");
  if (!existsSync(base)) return null;
  const versions = readdirSync(base)
    .filter((v) => /^v\d+$/.test(v) && existsSync(path.join(base, v, "output")))
    .sort((a, b) => Number(b.slice(1)) - Number(a.slice(1)));
  return versions[0] ? { dir: path.join(base, versions[0], "output"), version: versions[0] } : null;
}

export const HOLDOUT = path.join(ROOT, "samples", "holdout", "syn_chem_kinetics.png");
