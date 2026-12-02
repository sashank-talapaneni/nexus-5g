import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import type { TwinNode } from "../../mocks/nodes";
import { useUi } from "../../store/ui";
import { Graph2D, type Overlay } from "../IsoTwin";
import { FALLBACK_MESSAGE, forced2d, webglAvailable } from "./fallback";
import type { Edge } from "./layout";

const ThreeScene = lazy(() => import("./ThreeScene"));

export type TwinView = "3d" | "2d";

/**
 * Which view is showing and why. Starts in 3D; drops to 2D (once, with a message) when WebGL is
 * missing, `?twin=2d` is set, or the scene reports an error or a sustained low frame rate.
 */
const unavailable = () => forced2d(window.location.search) || !webglAvailable();

export function useTwinView(initial: TwinView = "3d") {
  // decided before the first render so the 3D scene is never mounted when it cannot work
  const [view, setView] = useState<TwinView>(() => (initial === "3d" && unavailable() ? "2d" : initial));
  const [notice, setNotice] = useState<string | null>(() => (initial === "3d" && unavailable() ? FALLBACK_MESSAGE : null));
  useEffect(() => {
    if (view === "3d" && unavailable()) {
      setView("2d");
      setNotice(FALLBACK_MESSAGE);
    }
  }, [view]);
  const fallback = useCallback((reason: string) => {
    console.info("3D twin fallback:", reason);
    setView("2d");
    setNotice(FALLBACK_MESSAGE);
  }, []);
  const choose = useCallback((v: TwinView) => {
    setNotice(null);
    setView(v);
  }, []);
  return { view, notice, fallback, choose };
}

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export function Twin({
  view,
  notice,
  onFallback,
  nodes,
  selected,
  onSelect,
  overlay,
  edges,
  variant,
}: {
  view: TwinView;
  notice: string | null;
  onFallback: (reason: string) => void;
  nodes: TwinNode[];
  selected: string;
  onSelect: (id: string) => void;
  overlay?: Overlay;
  edges?: Edge[];
  variant: "slice" | "full";
}) {
  const reduce = useUi((s) => s.reduceMotion);
  const animate = !reduce && !prefersReducedMotion();
  return (
    <div data-testid="twin" data-view={view}>
      {notice && (
        <div className="note warn" role="status" data-testid="twin-notice" style={{ margin: "6px 0" }}>
          {notice}
        </div>
      )}
      {view === "3d" ? (
        <Suspense fallback={<div className="sub" style={{ height: variant === "slice" ? 322 : 440, display: "grid", placeItems: "center" }}>Loading 3D twin…</div>}>
          <ThreeScene nodes={nodes} selected={selected} onSelect={onSelect} overlay={overlay} edges={edges} variant={variant} animate={animate} onFail={onFallback} />
        </Suspense>
      ) : (
        <Graph2D nodes={nodes} selected={selected} onSelect={onSelect} overlay={overlay} edges={edges} compact={variant === "slice"} />
      )}
    </div>
  );
}
