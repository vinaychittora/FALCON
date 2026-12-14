// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
/**
 * The dot on the live picture (12 Dec 2026), in place of the node card under the station bar:
 * one glance says whether the stream is well. Green (slow pulse) = observing, pictures
 * arriving, nothing to report; yellow = observing, but one of the warning signals Live already
 * has is up; red = the picture stopped arriving or FALCON cannot be reached. No dot when
 * nothing is being observed. Its words already stand in the status line or in the line under
 * the picture; beside the dot they show only in full screen, where those lines are hidden.
 */
import type { LiveState } from "../types";

/** Pictures missing this long count as stopped (shorter: the player is catching up). */
export const PICTURE_STOPPED_MS = 5000;
/** Before the first picture of a start: the 4K camera may take this long to deliver it. */
export const FIRST_PICTURE_MS = 20_000;

/** How long a missing picture may take before it counts as stopped. */
export function pictureLimit(firstPicture: boolean): number {
  return firstPicture ? FIRST_PICTURE_MS : PICTURE_STOPPED_MS;
}
/** FALCON asks the node every 5 s; an answer older than this is old. */
export const NODE_CHECK_OLD_MS = 30_000;

/** When this page last saw each node's checked_at change, on this browser's own clock: the
 * node's age never compares the phone's clock with the PC's. */
const seenChecks = new Map<string, { checkedAt: string; at: number }>();

/** Called with every node list the page receives. */
export function noteChecks(
  nodes: readonly { node_id: string; checked_at: string | null }[],
  now = Date.now(),
): void {
  for (const node of nodes) {
    if (!node.checked_at) continue;
    if (seenChecks.get(node.node_id)?.checkedAt !== node.checked_at)
      seenChecks.set(node.node_id, { checkedAt: node.checked_at, at: now });
  }
}

/** The page came back into view: count each node's 30 s anew from now, so an old sighting
 * from before the pause does not flash "not checked lately" before the next poll. */
export function restartChecks(now = Date.now()): void {
  for (const seen of seenChecks.values()) seen.at = now;
}

/** Only for tests. */
export function forgetChecks(): void {
  seenChecks.clear();
}

/** What is wrong with the observing node, in words for "Node …", or "". */
export function nodeIssue(
  node: { node_id: string; online: boolean; checked_at: string | null } | null | undefined,
  now = Date.now(),
): "" | "not reachable" | "not checked lately" {
  if (!node) return "";
  if (!node.online) return "not reachable";
  const seen = seenChecks.get(node.node_id);
  return seen && seen.checkedAt === node.checked_at && now - seen.at <= NODE_CHECK_OLD_MS
    ? ""
    : "not checked lately";
}

export interface LiveDotInput {
  status: LiveState["status"] | undefined;
  /** Two requests in a row did not reach FALCON (the status line's "Can't reach FALCON"). */
  falconDown: boolean;
  /** This source has no camera: there is no picture to wait for. */
  audioOnly: boolean;
  /** How long the player has been without a fresh picture (0: arriving). */
  pictureMissingMs: number;
  /** No picture has arrived yet in this start (FALCON has no preview frame). */
  firstPicture?: boolean;
  /** Camera picture arriving damaged (the line under the picture says how). */
  pictureDamaged: boolean;
  /** While the microphone mark under the picture is red (stalled, failing, wrong speed, clock
   * off): its words there ("retrying"); else "". */
  microphone: string;
  /** nodeIssue() of the observing sensor node ("" for none or an IP camera alone). */
  node: "" | "not reachable" | "not checked lately";
  /** Heat protection when not Normal ("Paused (too hot)", "Slowed by heat"), else "". */
  heat: string;
}

export interface LiveDot {
  tone: "good" | "warn" | "bad";
  /** A few plain words: full screen, tooltip and screen readers. */
  reason: string;
}

export function liveDot(input: LiveDotInput): LiveDot | null {
  const { status } = input;
  // Stopped (or stopping) by the owner: no dot. A stop with an error is red.
  if (status === "failed") return { tone: "bad", reason: "Stopped with an error" };
  if (status !== "connecting" && status !== "live" && status !== "reconnecting") return null;
  if (input.falconDown) return { tone: "bad", reason: "Can't reach FALCON" };
  const picture = !input.audioOnly;
  if (picture && input.pictureMissingMs >= pictureLimit(!!input.firstPicture))
    return { tone: "bad", reason: "Picture stopped" };
  if (status === "reconnecting") return { tone: "warn", reason: "Reconnecting" };
  // The same words as the camera part of the line under the picture.
  if (picture && input.pictureMissingMs > 0) return { tone: "warn", reason: "Waiting for the picture" };
  if (status === "connecting") return { tone: "warn", reason: "Connecting" };
  if (input.pictureDamaged) return { tone: "warn", reason: "Picture not whole" };
  if (input.microphone) return { tone: "warn", reason: `Microphone ${input.microphone}` };
  if (input.node === "not reachable") return { tone: "warn", reason: "Node not reachable" };
  if (input.node) return { tone: "warn", reason: "Node not checked lately" };
  if (input.heat) return { tone: "warn", reason: input.heat };
  return { tone: "good", reason: "Live, all normal" };
}
