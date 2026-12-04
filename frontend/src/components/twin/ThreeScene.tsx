import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Canvas, useFrame, type ThreeEvent } from "@react-three/fiber";
import { Edges, Html, Line, MapControls, OrthographicCamera } from "@react-three/drei";
import type { Group, Mesh, MeshBasicMaterial } from "three";
import type { NodeStatus, TwinNode } from "../../mocks/nodes";
import { FpsMonitor } from "./fallback";
import { chainEdges, place, sliceRange, type Edge } from "./layout";

/** Face tones from the design PDF: top, left, right. Flat shaded, no lights. */
const TONE: Record<NodeStatus, [string, string, string]> = {
  nom: ["#c4b5fd", "#7c3aed", "#5b21b6"],
  warn: ["#fde68a", "#d97706", "#92400e"],
  fault: ["#fda4af", "#e11d48", "#9f1239"],
  none: ["#b6b1d9", "#6b6690", "#4a4668"],
};
const WORD: Record<NodeStatus, string> = { nom: "nominal", warn: "warning", fault: "fault", none: "not scored" };
const BOX: [number, number, number] = [1.4, 1.1, 1.4];
const ISO: [number, number, number] = [10, 10, 10]; // fixed isometric angle, never changes
export const ZOOM_MIN = 0.6;
export const ZOOM_MAX = 1.6;

export interface SceneOverlay {
  source?: string | null;
  neighbours?: Record<string, string>;
}

export interface SceneProps {
  nodes: TwinNode[];
  selected: string;
  onSelect: (id: string) => void;
  overlay?: SceneOverlay;
  edges?: Edge[];
  variant: "slice" | "full";
  animate: boolean;
  onFail: (reason: string) => void;
}

function NodeBox({
  node,
  x,
  z,
  selected,
  ring,
  relation,
  animate,
  hover,
  setHover,
  onSelect,
}: {
  node: TwinNode;
  x: number;
  z: number;
  selected: boolean;
  ring?: "source" | "neighbour";
  relation?: string;
  animate: boolean;
  hover: string | null;
  setHover: (id: string | null) => void;
  onSelect: (id: string) => void;
}) {
  const body = useRef<Group>(null);
  const glow = useRef<Mesh>(null);
  const [top, left, right] = TONE[node.status];
  const fault = node.status === "fault";
  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (body.current) body.current.position.y = fault && animate ? Math.sin(t * 2) * 0.1 : 0;
    if (glow.current) {
      const m = glow.current.material as MeshBasicMaterial;
      m.opacity = animate ? 0.28 + 0.14 * Math.sin(t * 2.4) : 0.32;
    }
  });
  const showLabel = hover === node.id || selected;
  return (
    <group position={[x, 0, z]}>
      {fault && (
        <mesh ref={glow} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.02, 0]}>
          <circleGeometry args={[1.7, 40]} />
          <meshBasicMaterial color="#fb7185" transparent opacity={0.3} depthWrite={false} />
        </mesh>
      )}
      {ring && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
          <ringGeometry args={[1.15, 1.3, 48]} />
          <meshBasicMaterial color={ring === "source" ? "#fb7185" : "#c4b5fd"} transparent opacity={ring === "source" ? 1 : 0.8} />
        </mesh>
      )}
      <group ref={body}>
        <mesh
          position={[0, BOX[1] / 2, 0]}
          onClick={(e: ThreeEvent<MouseEvent>) => {
            e.stopPropagation();
            onSelect(node.id);
          }}
          onPointerOver={(e: ThreeEvent<PointerEvent>) => {
            e.stopPropagation();
            setHover(node.id);
            document.body.style.cursor = "pointer";
          }}
          onPointerOut={() => {
            setHover(null);
            document.body.style.cursor = "";
          }}
        >
          <boxGeometry args={BOX} />
          {/* order: +x, -x, +y, -y, +z, -z. The camera sees +x (dark), +y (top), +z (mid). */}
          <meshBasicMaterial attach="material-0" color={right} />
          <meshBasicMaterial attach="material-1" color={right} />
          <meshBasicMaterial attach="material-2" color={top} />
          <meshBasicMaterial attach="material-3" color={top} />
          <meshBasicMaterial attach="material-4" color={left} />
          <meshBasicMaterial attach="material-5" color={left} />
          {selected && <Edges color="#ffffff" />}
        </mesh>
        {showLabel && (
          <Html position={[0, BOX[1] + 0.5, 0]} center zIndexRange={[20, 0]} style={{ pointerEvents: "none" }}>
            <div className="twin-label" data-testid="twin-label">
              <b className="mono">{node.id}</b>
              <span>
                {WORD[node.status]}
                {ring === "source" ? " · ranked source" : relation ? ` · ${relation}` : ""}
              </span>
            </div>
          </Html>
        )}
      </group>
    </group>
  );
}

function Link({ a, b, hot, animate }: { a: [number, number, number]; b: [number, number, number]; hot: boolean; animate: boolean }) {
  const ref = useRef<{ material: { dashOffset: number } } | null>(null);
  useFrame((_, dt) => {
    if (animate && ref.current) ref.current.material.dashOffset -= dt * 0.9;
  });
  return (
    <Line
      ref={ref as never}
      points={[a, b]}
      color={hot ? "#fb7185" : "#8b7fd6"}
      lineWidth={hot ? 2.4 : 1.8}
      dashed
      dashSize={0.28}
      gapSize={0.22}
    />
  );
}

function FpsProbe({ onFail }: { onFail: (reason: string) => void }) {
  const monitor = useRef(new FpsMonitor());
  useFrame(() => {
    if (monitor.current.tick(performance.now())) onFail("Frame rate stayed under 20 fps for 3 seconds");
  });
  return null;
}

function Scene({ nodes, selected, onSelect, overlay, edges, variant, animate, onFail }: SceneProps) {
  const [hover, setHover] = useState<string | null>(null);
  const [lo, hi] = sliceRange(nodes);
  const pos = useMemo(() => new Map(nodes.map((n) => [n.id, place(n, lo, hi)] as const)), [nodes, lo, hi]);
  const base = variant === "slice" ? 40 : 44;
  const list = edges && edges.length ? edges : chainEdges(nodes);
  const byId = new Map(nodes.map((n) => [n.id, n] as const));
  return (
    <>
      <OrthographicCamera makeDefault position={ISO} zoom={base} near={-100} far={100} />
      <MapControls
        makeDefault
        enableRotate={false}
        screenSpacePanning
        enableDamping={false}
        minZoom={base * ZOOM_MIN}
        maxZoom={base * ZOOM_MAX}
        target={[0, 0.4, 0]}
      />
      {list.map((e) => {
        const a = pos.get(e.source);
        const b = pos.get(e.target);
        const na = byId.get(e.source);
        const nb = byId.get(e.target);
        if (!a || !b || !na || !nb) return null;
        const hot = na.status === "fault" || nb.status === "fault";
        return <Link key={`${e.source}-${e.target}`} a={[a.x, 0.06, a.z]} b={[b.x, 0.06, b.z]} hot={hot} animate={animate} />;
      })}
      {nodes.map((n) => {
        const p = pos.get(n.id)!;
        const ring = overlay?.source === n.id ? "source" : overlay?.neighbours && n.id in overlay.neighbours ? "neighbour" : undefined;
        return (
          <NodeBox
            key={n.id}
            node={n}
            x={p.x}
            z={p.z}
            selected={n.id === selected}
            ring={ring}
            relation={overlay?.neighbours?.[n.id]}
            animate={animate}
            hover={hover}
            setHover={setHover}
            onSelect={onSelect}
          />
        );
      })}
      {animate && <FpsProbe onFail={onFail} />}
    </>
  );
}

class Boundary extends Component<{ onFail: (r: string) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error) {
    this.props.onFail(`3D rendering failed: ${error.message}`);
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

export default function ThreeScene(props: SceneProps) {
  const { onFail, variant } = props;
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const canvas = host.current?.querySelector("canvas");
    if (!canvas) return;
    const lost = (e: Event) => {
      e.preventDefault();
      onFail("The WebGL context was lost");
    };
    canvas.addEventListener("webglcontextlost", lost);
    return () => canvas.removeEventListener("webglcontextlost", lost);
  }, [onFail]);
  return (
    <div ref={host} style={{ width: "100%", height: variant === "slice" ? 322 : 440 }} data-testid="twin-3d" role="group" aria-label={variant === "slice" ? "3D isometric twin of one slice" : "3D isometric twin, 12 nodes"}>
      <Boundary onFail={onFail}>
        <Canvas
          dpr={[1, 1.5]}
          frameloop={props.animate ? "always" : "demand"}
          gl={{ antialias: true, powerPreference: "low-power" }}
          onCreated={({ gl }) => gl.setClearColor(0x000000, 0)}
        >
          <Scene {...props} />
        </Canvas>
      </Boundary>
    </div>
  );
}
