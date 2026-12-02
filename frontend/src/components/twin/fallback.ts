/** Rules for leaving the 3D twin (DECISIONS 1.4): no WebGL, or under 20 fps for 3 seconds. Pure and tested. */

export const MIN_FPS = 20;
export const LOW_FPS_MS = 3000;
export const FALLBACK_MESSAGE = "3D unavailable, showing 2D view";

/** True when a WebGL context can be created. A false answer sends the user straight to the 2D view. */
export function webglAvailable(doc: Document | undefined = typeof document === "undefined" ? undefined : document): boolean {
  if (!doc) return false;
  try {
    const canvas = doc.createElement("canvas");
    const gl = canvas.getContext("webgl2") ?? canvas.getContext("webgl");
    return !!gl;
  } catch {
    return false;
  }
}

/**
 * Frame-rate watchdog. Call `tick(now)` once per rendered frame with a millisecond clock.
 * It returns true once fps has stayed below `minFps` for `lowMs`. The first second is ignored
 * (shader compile), and a gap longer than `pauseMs` is a backgrounded tab, not a slow GPU.
 */
export class FpsMonitor {
  private start: number | null = null;
  private windowStart: number | null = null;
  private frames = 0;
  private lowSince: number | null = null;
  private last: number | null = null;
  tripped = false;

  constructor(
    private minFps = MIN_FPS,
    private lowMs = LOW_FPS_MS,
    private warmupMs = 1000,
    private sampleMs = 500,
    private pauseMs = 5000,
  ) {}

  /** Frames per second measured over the most recent sample window, or null before one exists. */
  fps: number | null = null;

  tick(now: number): boolean {
    if (this.tripped) return true;
    if (this.last !== null && now - this.last > this.pauseMs) this.reset();
    this.last = now;
    if (this.start === null) this.start = now;
    if (now - this.start < this.warmupMs) return false;
    if (this.windowStart === null) {
      this.windowStart = now;
      this.frames = 0;
      return false;
    }
    this.frames += 1;
    const span = now - this.windowStart;
    if (span >= this.sampleMs) {
      this.fps = (this.frames * 1000) / span;
      this.windowStart = now;
      this.frames = 0;
      if (this.fps < this.minFps) {
        this.lowSince ??= now - span;
        if (now - this.lowSince >= this.lowMs) this.tripped = true;
      } else {
        this.lowSince = null;
      }
    }
    return this.tripped;
  }

  reset(): void {
    this.start = null;
    this.windowStart = null;
    this.frames = 0;
    this.lowSince = null;
    this.last = null;
    this.fps = null;
  }
}

/** `?twin=2d` forces the 2D view (also used by tests); `?twin=3d` skips nothing, it only documents the default. */
export function forced2d(search: string): boolean {
  return new URLSearchParams(search).get("twin") === "2d";
}
