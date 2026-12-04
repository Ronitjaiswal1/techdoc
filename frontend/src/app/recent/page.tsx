"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { api, HAS_RESULT, TERMINAL, type TaskSummary } from "@/lib/api";
import { MODE, modeOf } from "@/lib/mode";
import { readRecent, removeRecent, type RecentEntry } from "@/lib/recent";
import { formatTime } from "@/lib/utils";

const TONE = { queued: "neutral", processing: "accent", completed: "ok", partial: "warn", failed: "danger", cancelled: "neutral" } as const;

let snapshot: RecentEntry[] | null = null;
const listeners = new Set<() => void>();
function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => listeners.delete(cb);
}
function getSnapshot() {
  if (snapshot === null) snapshot = readRecent();
  return snapshot;
}
function refresh() {
  snapshot = readRecent();
  listeners.forEach((l) => l());
}
const EMPTY: RecentEntry[] = [];

export default function RecentPage() {
  const recent = useSyncExternalStore(subscribe, getSnapshot, () => EMPTY);
  const ids = recent.map((r) => r.id);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["tasks", ids], queryFn: () => api.tasks(ids), enabled: ids.length > 0 });
  const byId = new Map((q.data?.tasks ?? []).map((t) => [t.task_id, t]));
  const del = useMutation({
    mutationFn: async (id: string) => {
      const t = byId.get(id);
      if (t && TERMINAL.includes(t.status)) await api.remove(id);
    },
    onSettled: (_d, _e, id) => {
      removeRecent(id);
      refresh();
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
  });

  return (
    <div className="mx-auto max-w-[900px] px-4 py-10 sm:px-6">
      <h1 className="font-serif text-3xl text-ink">Recent documents</h1>
      <p className="mt-2 max-w-[65ch] text-sm text-muted">
        Only documents uploaded from this browser are listed (stored locally; there are no accounts). Anyone with a document’s link
        can open it. Documents are deleted from the server after the retention period.
      </p>

      {recent.length === 0 ? (
        <div className="mt-10 rounded-[var(--radius-lg)] border border-dashed border-line-strong p-10 text-center">
          <p className="text-ink-2">No documents yet.</p>
          <Button asChild variant="primary" className="mt-4">
            <Link href="/upload">
              <Upload /> Upload a page
            </Link>
          </Button>
        </div>
      ) : (
        <>
          {q.isError ? (
            <Notice tone="danger" role="alert" className="mt-6">
              {q.error.message}
            </Notice>
          ) : null}
          <ul className="mt-6 divide-y divide-line overflow-hidden rounded-[var(--radius-md)] border border-line bg-surface" data-testid="recent-list">
            {recent.map((e) => {
              const t: TaskSummary | undefined = byId.get(e.id);
              const href = t && HAS_RESULT.includes(t.status) ? `/documents/${e.id}` : `/tasks/${e.id}`;
              return (
                <li key={e.id} className="flex items-center gap-3 px-4 py-3">
                  <Link href={href} className="min-w-0 flex-1 rounded-sm">
                    <span className="block truncate font-medium text-ink">{e.filename}</span>
                    <span className="block text-xs text-muted">{formatTime(e.createdAt)}</span>
                  </Link>
                  {t ? (
                    <Badge tone={TONE[t.status]}>
                      {t.status}
                      {modeOf(t.mode, t.live) && HAS_RESULT.includes(t.status) ? ` · ${MODE[modeOf(t.mode, t.live)!].badge}` : ""}
                      {t.status === "queued" && t.batch_state === "waiting" ? " · waiting for batch run" : ""}
                    </Badge>
                  ) : q.isLoading ? null : (
                    <Badge>no longer on server</Badge>
                  )}
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Delete ${e.filename}`}
                    disabled={del.isPending || (t ? !TERMINAL.includes(t.status) : false)}
                    onClick={() => {
                      if (confirm(`Delete “${e.filename}” from the server and this list?`)) del.mutate(e.id);
                    }}
                  >
                    <Trash2 />
                  </Button>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
