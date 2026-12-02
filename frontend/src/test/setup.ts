import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { useLive } from "../live/store";
import { useUi } from "../store/ui";
import { installNetwork, routes } from "./fakes";

// jsdom has no WebGL: report no context quietly so the twin takes its 2D fallback.
HTMLCanvasElement.prototype.getContext = (() => null) as never;

// Every test starts with a quiet backend: three healthy ticks over HTTP, a WebSocket that never opens.
beforeEach(() => {
  installNetwork(routes());
  useLive.getState().reset();
  useUi.setState({ nodeChosen: false });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
