// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { expect, it } from "vitest";
import { frameStep } from "./inaturalist";

it("steps one picture of the recording itself", () => {
  expect(frameStep({ fps: 20 })).toBeCloseTo(0.05);
  expect(frameStep({ fps: 15 })).toBeCloseTo(1 / 15);
  expect(frameStep({})).toBeCloseTo(1 / 15); // an older server says nothing
  expect(frameStep({ fps: null })).toBeCloseTo(1 / 15);
  expect(frameStep({ fps: 0 })).toBeCloseTo(1 / 15);
});
