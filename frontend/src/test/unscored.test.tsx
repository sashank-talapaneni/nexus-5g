import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Graph2D } from "../components/IsoTwin";
import { liveNodes } from "../mocks/nodes";

describe("a node with no score", () => {
  it("is never drawn as nominal", () => {
    const nodes = liveNodes({ gnb_1: { score: 0.02 } });
    render(<Graph2D nodes={nodes} selected="gnb_1" onSelect={() => {}} />);
    expect(screen.getByRole("button", { name: /^gnb_1, nominal/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^upf_1, not scored/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^upf_1, nominal/ })).toBeNull();
  });
});
