// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { describe, expect, it } from "vitest";
import { autoStartSource } from "./SensorsPage";

describe("Start automatically: the source line", () => {
  it("names the source used last", () => {
    expect(
      autoStartSource({ last_used: true, source_name: "falcon-node · Backyard camera + node sound" }),
    ).toBe("Source: the one used last (now: falcon-node · Backyard camera + node sound)");
  });
  it("before anything is observed, points to Live", () => {
    expect(autoStartSource({ last_used: false, source_name: null })).toBe("Source: the one you start on Live");
    expect(autoStartSource({ last_used: false, source_name: "Backyard camera" })).toBe(
      "Source: the one you start on Live (until then: Backyard camera)",
    );
  });
});
