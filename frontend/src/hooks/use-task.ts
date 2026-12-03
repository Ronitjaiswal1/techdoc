"use client";

import { useQuery } from "@tanstack/react-query";
import { api, HAS_RESULT, TERMINAL, type StatusResponse } from "@/lib/api";

/** Polls the real task status until it is terminal (no client-side simulation of progress). */
export function useTaskStatus(id: string) {
  return useQuery<StatusResponse>({
    queryKey: ["status", id],
    queryFn: () => api.status(id),
    refetchInterval: (q) => (q.state.data && TERMINAL.includes(q.state.data.status) ? false : 1500),
    retry: (n, e) => n < 2 && !(e instanceof Error && "status" in e && (e as { status: number }).status === 404),
  });
}

export function useTaskResult(id: string, enabled = true) {
  return useQuery({
    queryKey: ["result", id],
    queryFn: () => api.result(id),
    enabled,
    staleTime: Infinity,
    retry: 1,
  });
}

export const hasResult = (s?: StatusResponse) => !!s && HAS_RESULT.includes(s.status);
