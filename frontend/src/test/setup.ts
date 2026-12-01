import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { useLive } from "../live/store";
import { installNetwork, stateOf } from "./fakes";

// Every test starts with a quiet backend: three healthy ticks over HTTP, a WebSocket that never opens.
beforeEach(() => {
  installNetwork(() => stateOf([0, 1, 2]));
  useLive.getState().reset();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
