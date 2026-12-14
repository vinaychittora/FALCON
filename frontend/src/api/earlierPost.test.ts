// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "./client";
import { EARLIER_LINE, earlierPost, postPreview } from "./inaturalist";

vi.mock("./client", () => ({ api: vi.fn() }));

describe("posting a visit again (13 Dec 2026)", () => {
  beforeEach(() => {
    vi.mocked(api).mockReset();
    vi.mocked(api).mockResolvedValue({});
  });

  it("asks about the earlier post of that one visit, by a read only", async () => {
    await earlierPost("job:bout-1");
    expect(api).toHaveBeenCalledWith("/inaturalist/visits/job%3About-1/earlier");
    expect(vi.mocked(api).mock.calls[0]).toHaveLength(1); // a GET: no method, no body
  });

  it("previews as a first post only when asked to", async () => {
    await postPreview("v1");
    await postPreview("v1", true);
    expect(vi.mocked(api).mock.calls.map((call) => call[0])).toEqual([
      "/inaturalist/visits/v1/preview",
      "/inaturalist/visits/v1/preview?repost=true",
    ]);
  });

  it("has one plain line for each answer", () => {
    expect(EARLIER_LINE).toEqual({
      asking: "Looking at your earlier post on iNaturalist…",
      there: "Already posted. To post it again, delete your observation on iNaturalist first.",
      gone: "Your earlier post is no longer on iNaturalist. You can post this record again.",
      unknown: "FALCON could not look at your earlier post on iNaturalist.",
    });
  });
});
