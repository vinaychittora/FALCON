// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { speechLine, type VisitSound } from "../api/inaturalist";
import SoundTrim, { trimPlayAt } from "./SoundTrim";

const SOUND: VisitSound = {
  kind: "audio",
  evidence_id: "s1",
  window: [0, 10],
  heard: [{ start: 4, end: 5, confidence: 0.8 }],
  trim: [1, 8],
  include: true,
  speech: [
    [2, 3],
    [6, 7],
    [9, 9.5],
  ],
  note: null,
};

const html = (sound: VisitSound) =>
  renderToStaticMarkup(
    <SoundTrim
      encounterId="v1"
      sound={sound}
      include
      trim={[1, 8]}
      onInclude={() => {}}
      onTrim={() => {}}
    />,
  );

describe("Sound on the posting page", () => {
  it("counts the speech stretches silenced in the trimmed part and marks them", () => {
    expect(speechLine(SOUND, [1, 8])).toBe(
      "FALCON silenced 2 speech stretches. Listen before you post.",
    );
    expect(speechLine(SOUND, [6.5, 8])).toBe(
      "FALCON silenced 1 speech stretch. Listen before you post.",
    );
    expect(html(SOUND).match(/sound-trim-speech/g)).toHaveLength(3);
  });

  it("says when it found no speech, and when nothing checked the sound", () => {
    expect(speechLine({ ...SOUND, speech: [] }, [1, 8])).toBe(
      "FALCON found no speech in this sound. Listen before you post.",
    );
    const unchecked = {
      ...SOUND,
      speech: null,
      note: "FALCON has not checked this sound for voices. Listen to it before you post.",
    };
    expect(html(unchecked)).toContain("has not checked this sound for voices");
    expect(html(unchecked)).not.toContain("sound-trim-speech");
  });

  it("tells the owner when an older record had voices silenced at home", () => {
    expect(html({ ...SOUND, already_cut: true })).toContain(
      "Voices in this older record were already silenced when it was saved.",
    );
  });

  it("shows the spectrogram in grey and no play line before playing", () => {
    expect(html(SOUND)).toContain('class="spec-gray"');
    expect(html(SOUND)).not.toContain("spec-playhead");
  });

  it("places the play line at the trim's start plus the player's time", () => {
    expect(trimPlayAt(1, 8, 0, false)).toBeNull();
    expect(trimPlayAt(1, 8, 0, true)).toBe(1);
    expect(trimPlayAt(1, 8, 2.5, true)).toBe(3.5);
    expect(trimPlayAt(1, 8, 9, true)).toBe(8);
  });
});
