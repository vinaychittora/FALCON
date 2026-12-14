// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { describe, expect, it } from "vitest";
import { cameraPageUrl } from "./SensorSettings";

describe("the IP camera's own settings page", () => {
  it("is http on the stream address's host, without path, port or query", () => {
    expect(cameraPageUrl("rtsps://192.0.2.10:554/video/live?channel=1&subtype=0")).toBe(
      "http://192.0.2.10/",
    );
    expect(cameraPageUrl("rtsp://camera.local/stream1")).toBe("http://camera.local/");
    expect(cameraPageUrl("rtsp://[fd00::5]:554/x")).toBe("http://[fd00::5]/");
    expect(cameraPageUrl("not a stream")).toBeNull();
  });
});
