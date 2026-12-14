// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { StreamDot } from "../pages/LivePage";
import {
  forgetChecks,
  liveDot,
  nodeIssue,
  noteChecks,
  pictureLimit,
  restartChecks,
  type LiveDotInput,
} from "./liveDot";

const NOW = Date.parse("2026-12-12T15:00:00Z");
const well: LiveDotInput = {
  status: "live",
  falconDown: false,
  audioOnly: false,
  pictureMissingMs: 0,
  pictureDamaged: false,
  microphone: "",
  node: "",
  heat: "",
};

describe("the stream dot", () => {
  it("is green while observing with nothing to report", () => {
    expect(liveDot(well)).toEqual({ tone: "good", reason: "Live, all normal" });
  });

  it("is absent when the owner stopped observing", () => {
    for (const status of ["idle", "stopped", "stopping", undefined] as const)
      expect(liveDot({ ...well, status })).toBeNull();
  });

  it("is yellow for each warning signal", () => {
    const cases: [Partial<LiveDotInput>, string][] = [
      [{ status: "reconnecting" }, "Reconnecting"],
      [{ pictureMissingMs: 1200 }, "Waiting for the picture"],
      [{ status: "connecting" }, "Connecting"],
      [{ pictureDamaged: true }, "Picture not whole"],
      [{ microphone: "retrying" }, "Microphone retrying"],
      [{ node: "not reachable" }, "Node not reachable"],
      [{ node: "not checked lately" }, "Node not checked lately"],
      [{ heat: "Slowed by heat" }, "Slowed by heat"],
    ];
    for (const [change, reason] of cases)
      expect(liveDot({ ...well, ...change })).toEqual({ tone: "warn", reason });
  });

  it("is red when the picture stops, FALCON is lost or the session failed", () => {
    expect(liveDot({ ...well, pictureMissingMs: 5000 })?.reason).toBe("Picture stopped");
    expect(liveDot({ ...well, falconDown: true, pictureDamaged: true })).toEqual({
      tone: "bad",
      reason: "Can't reach FALCON",
    });
    expect(liveDot({ ...well, status: "failed" })?.tone).toBe("bad");
  });

  it("gives the first picture of a start 20 s, a stalled picture 5 s", () => {
    const first = { ...well, firstPicture: true };
    expect(liveDot({ ...first, pictureMissingMs: 5000 })).toEqual({ tone: "warn", reason: "Waiting for the picture" });
    expect(liveDot({ ...first, pictureMissingMs: 19_999 })?.tone).toBe("warn");
    expect(liveDot({ ...first, pictureMissingMs: 20_000 })).toEqual({ tone: "bad", reason: "Picture stopped" });
    expect(liveDot({ ...well, pictureMissingMs: 4999 })?.tone).toBe("warn");
    expect(liveDot({ ...well, pictureMissingMs: 5000 })?.tone).toBe("bad");
    expect(pictureLimit(true)).toBe(20_000);
    expect(pictureLimit(false)).toBe(5000);
  });

  it("counts a node's 30 s anew when the page comes back into view", () => {
    forgetChecks();
    const node = { node_id: "n", online: true, checked_at: "2026-12-12T14:59:00Z" };
    noteChecks([node], NOW);
    // Ten minutes in the background: the last change seen is old.
    expect(nodeIssue(node, NOW + 600_000)).toBe("not checked lately");
    restartChecks(NOW + 600_000);
    expect(nodeIssue(node, NOW + 600_000)).toBe("");
    expect(nodeIssue(node, NOW + 629_000)).toBe("");
    // Still no new check 30 s after the return: old again.
    expect(nodeIssue(node, NOW + 631_000)).toBe("not checked lately");
    forgetChecks();
  });

  it("waits for no picture on a source without a camera", () => {
    expect(liveDot({ ...well, audioOnly: true, pictureMissingMs: 9000 })?.tone).toBe("good");
  });

  it("calls a node old only after 30 s on this page's own clock, whatever the PC's says", () => {
    // The browser clock 5 minutes ahead of the PC, then 5 minutes behind: still green.
    for (const offset of [5 * 60_000, -5 * 60_000]) {
      forgetChecks();
      const pc = (seconds: number) => new Date(NOW - offset + seconds * 1000).toISOString();
      const node = (seconds: number) => ({ node_id: "n", online: true, checked_at: pc(seconds) });
      noteChecks([node(0)], NOW);
      expect(nodeIssue(node(0), NOW + 4000)).toBe("");
      noteChecks([node(5)], NOW + 5000);  // FALCON checked again
      expect(nodeIssue(node(5), NOW + 30_000)).toBe("");
      // No new check for more than 30 s: old.
      expect(nodeIssue(node(5), NOW + 36_000)).toBe("not checked lately");
    }
    forgetChecks();
    expect(nodeIssue({ node_id: "n", online: true, checked_at: null }, NOW)).toBe("not checked lately");
    expect(nodeIssue({ node_id: "n", online: false, checked_at: null }, NOW)).toBe("not reachable");
    expect(nodeIssue(undefined, NOW)).toBe("");
  });

  it("has a name for screen readers and words only in full screen", () => {
    const warn = { tone: "warn", reason: "Reconnecting" } as const;
    const page = renderToStaticMarkup(<StreamDot dot={warn} words={false} />);
    expect(page).toContain('role="img"');
    expect(page).toContain('aria-label="Stream: Reconnecting"');
    expect(page).toContain('title="Stream: Reconnecting"');
    expect(page).not.toContain(">Reconnecting<");
    expect(renderToStaticMarkup(<StreamDot dot={warn} words />)).toContain(">Reconnecting<");
    const good = renderToStaticMarkup(<StreamDot dot={{ tone: "good", reason: "Live, all normal" }} words />);
    expect(good).not.toContain(">Live, all normal<");
    expect(good).toContain("tone-good");
  });
});
