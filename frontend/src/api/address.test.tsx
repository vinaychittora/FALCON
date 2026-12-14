// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  COUNT_STATUS,
  rangeParams,
  readReviewAddress,
  readSummaryAddress,
  REVIEW_DEFAULTS,
  reviewHash,
  SUMMARY_DEFAULTS,
  summaryHash,
  summaryLink,
} from "./address";
import { CountLink, SummaryView } from "../pages/SummaryPage";
import type { Summary } from "./summary";

const SESSION = "a".repeat(24);

describe("filters in the address (12 Dec 2026)", () => {
  it("leaves defaults out and reads back every Review filter", () => {
    expect(reviewHash(REVIEW_DEFAULTS)).toBe("#/review");
    const state = {
      ...REVIEW_DEFAULTS,
      status: "",
      period: "custom" as const,
      from: "2026-12-01T06:00",
      to: "2026-12-02T18:30",
      modality: "seen_and_heard",
      species: "Ficedula albicilla",
      query: "fly",
      scope: "all" as const,
      source: SESSION,
      minScore: "0.5",
      showHidden: true,
      unidentified: true,
    };
    const hash = reviewHash(state);
    expect(hash).toContain("status=all");
    expect(hash).toContain("media=both");
    expect(hash).toContain("species=Ficedula+albicilla");
    expect(readReviewAddress(hash)).toEqual(state);
  });

  it("keeps the old session links and the remembered Show hidden for a bare address", () => {
    expect(readReviewAddress(`#/review?source=${SESSION}`)).toMatchObject({ source: SESSION, period: "all" });
    expect(readReviewAddress("#/review", { showHidden: true }).showHidden).toBe(true);
    // An address with filters decides every filter: no hidden=1 means off.
    expect(readReviewAddress("#/review?status=confirmed", { showHidden: true }).showHidden).toBe(false);
    expect(readReviewAddress("#/review?status=nonsense&session=bad").status).toBe("unreviewed");
    expect(readReviewAddress("#/review?session=bad").source).toBe("");
  });

  it("round-trips the Summary's own filters", () => {
    expect(summaryHash(SUMMARY_DEFAULTS)).toBe("#/summary");
    const state = { period: "24h" as const, from: "", to: "", review: "verified" as const, source: SESSION };
    expect(readSummaryAddress(summaryHash(state))).toEqual(state);
  });

  it("links a number to the Review list with the same time, Count and session, nothing hidden", () => {
    const summary = { ...SUMMARY_DEFAULTS, period: "30d" as const, source: SESSION };
    const link = summaryLink(summary, { species: "Ficedula albicilla", modality: "audio" });
    expect(readReviewAddress(link ?? "")).toEqual({
      ...REVIEW_DEFAULTS,
      status: "counted",
      period: "30d",
      source: SESSION,
      species: "Ficedula albicilla",
      modality: "audio",
      showHidden: true,
    });
    expect(readReviewAddress(summaryLink({ ...summary, review: "verified" }, {}) ?? "").status).toBe("confirmed");
    // Everything except discarded has no Review status with the same visits: no link.
    expect(COUNT_STATUS.everything).toBeNull();
    expect(summaryLink({ ...summary, review: "everything" }, {})).toBeNull();
  });

  it("sends a rolling range by name and a fixed one by its bounds", () => {
    const bounds = { captured_from: "2026-12-01T00:00:00.000Z", captured_to: null };
    expect(rangeParams("7d", bounds)).toEqual({ period: "7d", captured_from: null, captured_to: null });
    expect(rangeParams("custom", bounds)).toEqual({ period: undefined, ...bounds });
    expect(rangeParams("all", { captured_from: null, captured_to: null }).period).toBeUndefined();
  });
});

describe("Summary numbers as links", () => {
  const summary: Summary = {
    totals: { visits: 4, records: 9, visual: 1, audio: 3, identified: 4, unresolved: 0, reviewed: 1, machine: 3, not_animal: 0 },
    species_count: 1,
    species: [{
      scientific_name: "Ficedula albicilla", common_name: "Taiga Flycatcher", visits: 4, reviewed: 1, machine: 3,
      visual: 1, audio: 3, first_seen: null, last_seen: null,
    }],
    groups: [],
    note: "",
  };

  it("makes heard 3 and seen 1 open Review, with a quiet link and a spoken label", () => {
    const html = renderToStaticMarkup(
      <SummaryView summary={summary} sessions={[]} onNavigate={() => {}} address={{ ...SUMMARY_DEFAULTS, period: "24h" }} />,
    );
    expect(html).toContain('href="#/review?status=counted&amp;time=24h&amp;media=sound&amp;species=Ficedula+albicilla&amp;hidden=1"');
    expect(html).toContain('href="#/review?status=counted&amp;time=24h&amp;media=video&amp;species=Ficedula+albicilla&amp;hidden=1"');
    expect(html).toContain('aria-label="3 sound visits of Taiga Flycatcher: open in Review"');
    expect(html).toContain('class="count-link"');
  });

  it("keeps numbers plain where Review cannot list exactly them", () => {
    const html = renderToStaticMarkup(
      <SummaryView summary={summary} sessions={[]} onNavigate={() => {}} address={{ ...SUMMARY_DEFAULTS, review: "everything" }} />,
    );
    expect(html).not.toContain("count-link");
    expect(renderToStaticMarkup(<CountLink value={0} href="#/review" label="x" />)).toBe("0");
  });
});
