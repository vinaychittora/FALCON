// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { describe, expect, it } from "vitest";
import { recordingsLines } from "./RecordingsLine";

describe("Recordings lines on System", () => {
  it("says what recordings use, then the keep rules, without a thinning date", () => {
    const [use, rules] = recordingsLines({
      used_bytes: 41.2e9, per_day_bytes: 1.3e9, kept_for_good: 2389, keep_days: 60, first_thinning: "2027-01-06",
    });
    expect(use).toBe("Recordings use 41 GB, about 1.3 GB a day · 2389 kept for good (confirmed or corrected)");
    expect(rules).toBe(
      "Discarded: deleted the next night · Not reviewed: deleted after 7 days · " +
        "Unsure: record kept, recording deleted after 60 days · Uncertain sound: not saved · " +
        "Night pictures below 0.50: not saved",
    );
    expect(use + rules).not.toContain("2027");
  });
});
