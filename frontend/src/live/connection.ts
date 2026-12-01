import { WS_URL, api } from "../api/client";
import type { StreamMessage } from "../api/types";
import { useLive } from "./store";

export interface Deps {
  createSocket: (url: string) => WebSocket;
  fetchState: typeof api.state;
  url: string;
}

const defaults: Deps = { createSocket: (u) => new WebSocket(u), fetchState: api.state, url: WS_URL };

export const BACKOFF_MS = [1000, 2000, 4000, 8000, 10000];

/**
 * Keeps the live store in sync: loads state over HTTP, then follows the WebSocket.
 * When the socket drops it shows "disconnected" and retries with backoff. After reconnecting it
 * catches up over HTTP with GET /api/state?since=<last frame time> (T12).
 */
export class LiveConnection {
  private ws: WebSocket | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private attempts = 0;
  private closed = false;
  private hadSocket = false;

  constructor(private deps: Deps = defaults) {}

  async start(): Promise<void> {
    this.closed = false;
    useLive.getState().setLink("connecting");
    await this.catchUp();
    this.open();
  }

  stop(): void {
    this.closed = true;
    if (this.timer) clearTimeout(this.timer);
    this.ws?.close();
    this.ws = null;
  }

  /** HTTP load: everything on the first call, only newer frames afterwards. */
  async catchUp(): Promise<void> {
    const st = useLive.getState();
    const ticks = st.ticks;
    const since = ticks.length ? ticks[ticks.length - 1].ts : undefined;
    try {
      st.applyState(await this.deps.fetchState(since));
    } catch (e) {
      st.setError((e as Error).message);
    }
  }

  private open(): void {
    if (this.closed) return;
    const ws = this.deps.createSocket(this.deps.url);
    this.ws = ws;
    ws.onopen = () => {
      this.attempts = 0;
      useLive.getState().setLink("live");
      // Anything missed while the socket was down is recovered over HTTP.
      if (this.hadSocket || !useLive.getState().loaded) void this.catchUp();
      this.hadSocket = true;
    };
    ws.onmessage = (ev: MessageEvent) => {
      let msg: StreamMessage;
      try {
        msg = JSON.parse(String(ev.data)) as StreamMessage;
      } catch {
        return;
      }
      const st = useLive.getState();
      if (msg.type === "frames") st.mergeFrames(msg.frames);
      else if (msg.type === "event") {
        if (msg.event === "fault_injected" && msg.ground_truth) st.addFault(msg.ground_truth);
        else if (msg.event === "faults_cleared") st.setFaults([]);
      }
    };
    ws.onclose = () => {
      if (this.closed) return;
      useLive.getState().setLink("disconnected");
      const delay = BACKOFF_MS[Math.min(this.attempts, BACKOFF_MS.length - 1)];
      this.attempts += 1;
      this.timer = setTimeout(() => this.open(), delay);
    };
    ws.onerror = () => ws.close();
  }
}
