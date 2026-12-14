// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { DEFAULT_IMPROVE, saveSoundVersion } from "../api/inaturalist";
import {
  CLIP_VERSIONS,
  cleanSoundUrl,
  clipPictureUrl,
  improvedClipUrl,
  reviewImprove,
  SoundClip,
  spectrogramShare,
} from "./EvidencePlayer";

describe("sound clip with Clean and a spectrogram", () => {
  it("plays the saved clip by default and offers the cleaned copy", () => {
    const html = renderToStaticMarkup(
      <SoundClip
        evidenceId="abc-1"
        url="/api/evidence/abc-1/media"
        onError={() => {}}
      />,
    );
    expect(html).toContain('src="/api/evidence/abc-1/media"');
    expect(html).toContain(">Clean<");
    expect(html).toContain("/api/evidence/abc-1/spectrogram.png");
    expect(cleanSoundUrl("abc-1")).toBe("/api/evidence/abc-1/clean.wav");
  });

  it("offers one switch: Original | Clean | Improved, Original first and chosen", () => {
    const html = renderToStaticMarkup(
      <SoundClip evidenceId="abc-1" url="/api/evidence/abc-1/media" onError={() => {}} />,
    );
    expect(html).toContain('role="group" aria-label="Sound to hear"');
    const labels = [...html.matchAll(/<button type="button" aria-pressed="(true|false)"[^>]*>([^<]+)<\/button>/g)]
      .map((m) => `${m[2]}:${m[1]}`);
    expect(labels).toEqual(["Original:true", "Clean:false", "Improved:false"]);
    expect(html).not.toContain('role="switch"'); // the old Clean switch is gone
  });

  it("asks for Improved with the posting-page sliders, voices over the whole clip", () => {
    expect(improvedClipUrl("abc 1", DEFAULT_IMPROVE)).toBe(
      "/api/evidence/abc%201/improved.wav?loudness=0.50&noise=0.50&low_hz=250&high_hz=24000&voices=0.50&voices_on=true",
    );
    const off = improvedClipUrl("abc-1", { ...DEFAULT_IMPROVE, voices: 0.8, voices_on: false });
    expect(off).toContain("voices=0.80");
    expect(off).toContain("voices_on=false");
    expect(CLIP_VERSIONS.map((v) => v.value)).toEqual(["original", "clean", "improved"]);
  });

  it("shows the picture of the chosen version (13 Dec 2026)", () => {
    const settings = { ...DEFAULT_IMPROVE, noise: 0.9, voices_on: false };
    expect(clipPictureUrl("abc 1", "original", settings)).toBe("/api/evidence/abc%201/spectrogram.png");
    expect(clipPictureUrl("abc 1", "clean", settings)).toBe("/api/evidence/abc%201/clean.png");
    // The improved picture has exactly the settings of the improved sound.
    expect(clipPictureUrl("abc 1", "improved", settings)).toBe(
      improvedClipUrl("abc 1", settings).replace("/improved.wav?", "/improved.png?"),
    );
  });

  it("starts Review's Improved with the posting page's sliders and Voices on, unstored", () => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => store.set(key, value),
      removeItem: (key: string) => store.delete(key),
    });
    saveSoundVersion("original", { ...DEFAULT_IMPROVE, noise: 0.8, voices_on: false });
    expect(reviewImprove()).toEqual({ ...DEFAULT_IMPROVE, noise: 0.8, voices_on: true });
    vi.unstubAllGlobals();
  });

  it("shows no sliders unless Improved is chosen", () => {
    const html = renderToStaticMarkup(
      <SoundClip evidenceId="abc-1" url="/api/evidence/abc-1/media" onError={() => {}} />,
    );
    expect(html).not.toContain("sv-sliders");
    expect(html).not.toContain("sound-trim-cut");
  });

  it("shows the spectrogram in grey and no play line before the clip's length is known", () => {
    const html = renderToStaticMarkup(
      <SoundClip evidenceId="abc-1" url="/api/evidence/abc-1/media" onError={() => {}} />,
    );
    expect(html).toContain('class="spec-gray"');
    expect(html).not.toContain("spec-playhead");
  });
});

describe("the play line on the spectrogram", () => {
  // The stored picture: 1024-sample windows every 256 samples over the sound padded by
  // 1024 samples of silence at both ends, stretched to the picture's width.
  const picture = (seconds: number, rate = 48000) => {
    const samples = Math.round(seconds * rate);
    const columns = 1 + Math.floor((samples + 1024) / 256);
    return { columns, centreOf: (sample: number) => ((sample + 512) / 256 + 0.5) / columns };
  };

  it("puts each moment on the column of the stored picture that holds it", () => {
    for (const duration of [13, 22, 180, 599]) {
      const { centreOf } = picture(duration);
      for (const t of [0, duration / 4, duration / 2, duration]) {
        expect(spectrogramShare(t, duration)).toBeCloseTo(centreOf(t * 48000), 9);
      }
    }
  });

  it("is within a pixel of plain time over length, even on a 2560 px screen", () => {
    for (const duration of [13, 22, 599]) {
      for (const t of [0, 1, duration / 2, duration - 1, duration]) {
        const pixels = Math.abs(spectrogramShare(t, duration) - t / duration) * 2560;
        expect(pixels).toBeLessThan(5);
      }
    }
    expect(Math.abs(spectrogramShare(11, 22) - 0.5) * 2560).toBeLessThan(1);
  });

  it("rises with time, stays inside the picture and is 0 without a length", () => {
    let last = -1;
    for (let t = 0; t <= 22; t += 0.25) {
      const share = spectrogramShare(t, 22);
      expect(share).toBeGreaterThan(last);
      expect(share).toBeGreaterThanOrEqual(0);
      expect(share).toBeLessThanOrEqual(1);
      last = share;
    }
    expect(spectrogramShare(5, 0)).toBe(0);
    expect(spectrogramShare(30, 22)).toBeLessThanOrEqual(1);
  });
});
