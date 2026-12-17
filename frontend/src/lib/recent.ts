/** "Recent documents" are the task ids this browser created, kept in localStorage.
 *  There is no server-side listing: a task id is the only key to a document (no accounts in the MVP). */
const KEY = "techdoc.recent.v1";
const MAX = 30;

/** ``kind: "pdf"`` entries are PDF job ids (opened at /pdf/<id>); older entries without a kind are page tasks. */
export type RecentEntry = { id: string; filename: string; createdAt: string; kind?: "page" | "pdf" };

export function readRecent(): RecentEntry[] {
  if (typeof window === "undefined") return [];
  try {
    const v = JSON.parse(window.localStorage.getItem(KEY) ?? "[]") as unknown;
    return Array.isArray(v) ? (v as RecentEntry[]).filter((e) => /^[0-9a-f]{32}$/.test(e?.id ?? "")) : [];
  } catch {
    return [];
  }
}

export function addRecent(e: RecentEntry) {
  const list = [e, ...readRecent().filter((x) => x.id !== e.id)].slice(0, MAX);
  window.localStorage.setItem(KEY, JSON.stringify(list));
}

export function removeRecent(id: string) {
  window.localStorage.setItem(KEY, JSON.stringify(readRecent().filter((x) => x.id !== id)));
}
