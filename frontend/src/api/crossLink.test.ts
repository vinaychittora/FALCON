// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { describe, expect, it } from "vitest";
import { recordingNote } from "../components/EvidencePlayer";

describe("seen and heard together", () => {
  it("says how long a stay has been recording", () => {
    const started = "2026-11-14T04:00:00Z";
    expect(
      recordingNote({ media_kind: "video", captured_at: started }, Date.parse(started) + 42_000),
    ).toMatch(/^Recording, 42 s so far/);
  });
});
