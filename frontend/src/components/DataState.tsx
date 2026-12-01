import type { ReactNode } from "react";

export type DataStatus = "loading" | "empty" | "error" | "disconnected" | "ready";

interface Props {
  status: DataStatus;
  children: ReactNode;
  /** One sentence, then one action (DECISIONS 1.7). */
  emptyText?: string;
  emptyActionLabel?: string;
  onEmptyAction?: () => void;
  /** What happened and what to do. */
  errorText?: string;
  onRetry?: () => void;
  minHeight?: number;
}

export function DataState({
  status,
  children,
  emptyText = "Nothing to show yet.",
  emptyActionLabel,
  onEmptyAction,
  errorText = "The data could not be loaded. Check that the backend is running, then retry.",
  onRetry,
  minHeight = 120,
}: Props) {
  if (status === "loading") {
    return (
      <div role="status" aria-label="Loading" style={{ minHeight }} className="col">
        <div className="skeleton" style={{ height: 18, width: "40%" }} />
        <div className="skeleton" style={{ height: 14 }} />
        <div className="skeleton" style={{ height: 14, width: "80%" }} />
        <div className="skeleton" style={{ height: 14, width: "60%" }} />
      </div>
    );
  }
  if (status === "empty") {
    return (
      <div className="col center" style={{ minHeight, justifyContent: "center", textAlign: "center" }}>
        <div className="t2">{emptyText}</div>
        {emptyActionLabel && (
          <button className="btn2" onClick={onEmptyAction}>
            {emptyActionLabel}
          </button>
        )}
      </div>
    );
  }
  if (status === "error") {
    return (
      <div role="alert" className="col center" style={{ minHeight, justifyContent: "center", textAlign: "center" }}>
        <div className="bad">{errorText}</div>
        <button className="btn2" onClick={onRetry}>
          Retry
        </button>
      </div>
    );
  }
  return (
    <>
      {status === "disconnected" && (
        <div role="status" className="chip amber" style={{ marginBottom: 8 }}>
          Reconnecting...
        </div>
      )}
      {children}
    </>
  );
}
