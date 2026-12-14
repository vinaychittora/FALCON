// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { StationBar } from "./LivePage";

const facts = [
  { label: "Air temperature", value: "22.2 °C" },
  { label: "Humidity", value: "59 %" },
  { label: "Pressure", value: "972.4 hPa", compact: "972 hPa" },
  { label: "Rain plate", value: "Dry" },
  { label: "Node CPU", value: "—" },
  { label: "Heat protection", value: "Normal" },
];

describe("Station now bar", () => {
  it("shows each reading once, with a name for screen readers and a tooltip", () => {
    const html = renderToStaticMarkup(<StationBar facts={facts} heat="" />);
    expect(html).toContain('aria-label="Station now"');
    expect(html).not.toContain("<details");
    for (const label of ["Air temperature", "Humidity", "Pressure", "Rain plate", "Node CPU"]) {
      expect(html).toContain(`title="${label}"`);
    }
    expect(html.match(/22\.2 °C/g)).toHaveLength(2); // the value and its spoken name
    expect(html).toContain(">972.4 hPa<");
    expect(html).toContain(">972 hPa<");
    expect(html).toContain("Node CPU no reading");
    expect(html).toContain(">—<");
    expect(html).not.toContain("Heat protection");
    expect(html).not.toContain("Normal");
  });

  it("shows heat protection only when it is not Normal", () => {
    const html = renderToStaticMarkup(<StationBar facts={facts} heat="Slowed by heat" />);
    expect(html).toContain("lv-sn-heat");
    expect(html).toContain('title="Heat protection"');
    expect(html).toContain(">Slowed by heat<");
  });
});
