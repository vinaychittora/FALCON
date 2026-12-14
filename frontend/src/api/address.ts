// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
/**
 * Review's and the Summary's filters in the address (12 Dec 2026), so a list can be
 * bookmarked, shared to this phone's home screen, reached with Back, and opened from a
 * Summary number. Defaults are left out.
 */
import type { ReviewPolicy } from "./summary";

export type Period = "24h" | "7d" | "30d" | "all" | "custom";
const PERIOD_VALUES: Period[] = ["24h", "7d", "30d", "all", "custom"];

export interface ReviewAddress {
  status: string; // "" = All
  period: Period;
  from: string; // datetime-local text, custom range only
  to: string;
  modality: string; // "", "visual", "audio", "seen_and_heard"
  species: string; // exact scientific name of the final identity
  query: string;
  scope: "live" | "all";
  source: string;
  minScore: string;
  showHidden: boolean;
  unidentified: boolean;
}

export const REVIEW_DEFAULTS: ReviewAddress = {
  status: "unreviewed",
  period: "7d",
  from: "",
  to: "",
  modality: "",
  species: "",
  query: "",
  scope: "live",
  source: "",
  minScore: "",
  showHidden: false,
  unidentified: false,
};

const STATUS_VALUES = ["unreviewed", "counted", "hidden", "confirmed", "unknown", "discarded"];
const MEDIA: Record<string, string> = { video: "visual", sound: "audio", both: "seen_and_heard" };
const MEDIA_NAME: Record<string, string> = { visual: "video", audio: "sound", seen_and_heard: "both" };

function queryOf(hash: string): URLSearchParams {
  return new URLSearchParams(hash.split("?")[1] ?? "");
}

/** True when the address carries any filter (then it decides every filter). */
export function hasQuery(hash: string): boolean {
  return [...queryOf(hash).keys()].length > 0;
}

export function readReviewAddress(hash: string, fallback: Partial<ReviewAddress> = {}): ReviewAddress {
  const q = queryOf(hash);
  const base = { ...REVIEW_DEFAULTS, ...(hasQuery(hash) ? {} : fallback) };
  const status = q.get("status");
  const time = q.get("time") as Period | null;
  const session = q.get("session") ?? q.get("source") ?? "";
  return {
    status: status === "all" ? "" : status && STATUS_VALUES.includes(status) ? status : base.status,
    // A session opened on its own (the sessions table) shows all of its time.
    period: time && PERIOD_VALUES.includes(time) ? time : session ? "all" : base.period,
    from: q.get("from") ?? "",
    to: q.get("to") ?? "",
    modality: MEDIA[q.get("media") ?? ""] ?? "",
    species: q.get("species") ?? "",
    query: q.get("q") ?? "",
    scope: q.get("scope") === "all" ? "all" : "live",
    source: /^[0-9a-f]{24}$/.test(session) ? session : "",
    minScore: q.get("score") ?? "",
    showHidden: hasQuery(hash) ? q.get("hidden") === "1" : base.showHidden,
    unidentified: q.get("unidentified") === "1",
  };
}

export function reviewHash(state: ReviewAddress): string {
  const q = new URLSearchParams();
  if (state.status !== REVIEW_DEFAULTS.status) q.set("status", state.status || "all");
  if (state.period !== REVIEW_DEFAULTS.period) q.set("time", state.period);
  if (state.period === "custom") {
    if (state.from) q.set("from", state.from);
    if (state.to) q.set("to", state.to);
  }
  if (state.modality) q.set("media", MEDIA_NAME[state.modality] ?? state.modality);
  if (state.species) q.set("species", state.species);
  if (state.query.trim()) q.set("q", state.query.trim());
  if (state.scope === "all") q.set("scope", "all");
  if (state.source) q.set("session", state.source);
  if (state.minScore !== "") q.set("score", state.minScore);
  if (state.showHidden) q.set("hidden", "1");
  if (state.unidentified) q.set("unidentified", "1");
  const text = q.toString();
  return "#/review" + (text ? `?${text}` : "");
}

export interface SummaryAddress {
  period: Period;
  from: string;
  to: string;
  review: ReviewPolicy;
  source: string;
}

export const SUMMARY_DEFAULTS: SummaryAddress = {
  period: "7d",
  from: "",
  to: "",
  review: "candidates",
  source: "",
};
const COUNT_NAME: Record<ReviewPolicy, string> = { candidates: "", verified: "verified", everything: "everything" };

export function readSummaryAddress(hash: string): SummaryAddress {
  const q = queryOf(hash);
  const time = q.get("time") as Period | null;
  const count = q.get("count");
  const session = q.get("session") ?? "";
  return {
    period: time && PERIOD_VALUES.includes(time) ? time : SUMMARY_DEFAULTS.period,
    from: q.get("from") ?? "",
    to: q.get("to") ?? "",
    review: count === "verified" ? "verified" : count === "everything" ? "everything" : "candidates",
    source: /^[0-9a-f]{24}$/.test(session) ? session : "",
  };
}

export function summaryHash(state: SummaryAddress): string {
  const q = new URLSearchParams();
  if (state.period !== SUMMARY_DEFAULTS.period) q.set("time", state.period);
  if (state.period === "custom") {
    if (state.from) q.set("from", state.from);
    if (state.to) q.set("to", state.to);
  }
  if (COUNT_NAME[state.review]) q.set("count", COUNT_NAME[state.review]);
  if (state.source) q.set("session", state.source);
  const text = q.toString();
  return "#/summary" + (text ? `?${text}` : "");
}

/**
 * Review's status with exactly the visits a Summary Count choice counts, or null when
 * Review has none ("Everything except discarded" also counts rejected detections and
 * people, which Review files under Discarded with the rest).
 */
export const COUNT_STATUS: Record<ReviewPolicy, string | null> = {
  candidates: "counted",
  verified: "confirmed",
  everything: null,
};

/** The Review list behind a Summary number: the same range, Count and session, nothing hidden. */
export function summaryLink(
  summary: SummaryAddress,
  extra: { species?: string; modality?: "visual" | "audio" },
): string | null {
  const status = COUNT_STATUS[summary.review];
  if (status === null) return null;
  return reviewHash({
    ...REVIEW_DEFAULTS,
    status,
    period: summary.period,
    from: summary.from,
    to: summary.to,
    source: summary.source,
    species: extra.species ?? "",
    modality: extra.modality ?? "",
    showHidden: true,
  });
}

/** Where to send a relative range: by name, so the server shares one counting pass. */
export function rangeParams(period: Period, bounds: { captured_from: string | null; captured_to: string | null }) {
  return period === "24h" || period === "7d" || period === "30d"
    ? { period, captured_from: null, captured_to: null }
    : { period: undefined, ...bounds };
}
