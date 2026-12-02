import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import type { Incident } from "../api/types";
import { useLive } from "./store";

export type IncidentLookup =
  | { status: "none" }
  | { status: "loading" }
  | { status: "error"; message: string; retry: () => void }
  | { status: "missing" }
  | { status: "ready"; incident: Incident };

/**
 * One incident by ID. The live store wins (it is updated by the stream); otherwise it is loaded over
 * HTTP, so an older incident opened from the audit page or a shared link still works.
 */
export function useIncident(id: string | null): IncidentLookup {
  const fromStore = useLive((s) => (id ? s.incidents[id] : undefined));
  const q = useQuery({
    queryKey: ["incident", id],
    queryFn: () => api.incident(id as string),
    enabled: !!id && !fromStore,
    retry: false,
  });
  if (!id) return { status: "none" };
  if (fromStore) return { status: "ready", incident: fromStore };
  if (q.isPending) return { status: "loading" };
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404) return { status: "missing" };
    return { status: "error", message: q.error.message, retry: () => void q.refetch() };
  }
  return { status: "ready", incident: q.data };
}
