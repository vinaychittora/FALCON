// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  activeLook,
  DEFAULT_LOOK,
  lookNeutral,
  photoUrl,
  savedLook,
  saveLook,
  sentCrop,
  type PictureLook,
  type SoundMode,
} from "../api/inaturalist";
import { picturesWaiting } from "../pages/postingView";
import PictureVersion, { caught, centredFill } from "./PictureVersion";
import { Settle, SETTLE_MS } from "./SoundVersion";

const html = (mode: SoundMode, look: PictureLook = DEFAULT_LOOK) =>
  renderToStaticMarkup(<PictureVersion mode={mode} look={look} onMode={() => {}} onLook={() => {}} />);

describe("Improved pictures on the posting page", () => {
  beforeEach(() => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => store.set(key, value),
      removeItem: (key: string) => store.delete(key),
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("shows only the switch for Original", () => {
    const page = html("original");
    expect(page).toContain('aria-pressed="true">Original');
    expect(page).not.toContain("sv-sliders");
  });

  it("shows four named sliders with one short help line each and one Reset for Improved", () => {
    const page = html("improved");
    const helps = [...page.matchAll(/class="sv-help"[^>]*>([^<]*)</g)].map((m) => m[1]);
    expect(helps).toEqual([
      "Darker to brighter.",
      "Flatter to stronger.",
      "Bright parts darker or lighter.",
      "Grain smoothed out.",
    ]);
    for (const name of ["Brightness", "Contrast", "Highlights", "Noise"]) expect(page).toContain(`>${name}<`);
    expect(page.match(/>Reset</g)).toHaveLength(1);
    expect(page).toMatch(/class="sv-reset" disabled=""/);
    expect(page).toContain('aria-valuetext="unchanged"');
    expect(page).toContain('aria-valuetext="none smoothed"');
    expect(html("improved", { ...DEFAULT_LOOK, noise: 0.4 })).not.toMatch(/class="sv-reset" disabled=""/);
  });

  it("asks for today's picture unless Improved has a slider off its start", () => {
    expect(activeLook({ mode: "original", look: { ...DEFAULT_LOOK, brightness: 0.8 } })).toBeNull();
    expect(activeLook({ mode: "improved", look: DEFAULT_LOOK })).toBeNull();
    expect(activeLook({ mode: "improved", look: { ...DEFAULT_LOOK, brightness: 0.501 } })).toBeNull(); // rounds to the start
    expect(lookNeutral({ ...DEFAULT_LOOK, noise: 0.004 })).toBe(true);
    const look = activeLook({ mode: "improved", look: { ...DEFAULT_LOOK, brightness: 0.6234, noise: 0.3 } });
    expect(look).toEqual({ brightness: 0.62, contrast: 0.5, highlights: 0.5, noise: 0.3 });
    expect(photoUrl("v1", "f1")).toBe("/api/inaturalist/visits/v1/photos/f1.jpg");
    expect(photoUrl("v1", "f1", [0.1, 0.2, 0.3, 0.4], look)).toBe(
      "/api/inaturalist/visits/v1/photos/f1.jpg?crop=0.1000,0.2000,0.3000,0.4000" +
        "&improved=true&brightness=0.62&contrast=0.50&highlights=0.50&noise=0.30",
    );
  });

  it("keeps the choice per visit in this browser; a new visit starts on Original at the start", () => {
    expect(savedLook("v1")).toEqual({ mode: "original", look: DEFAULT_LOOK });
    saveLook("v1", { mode: "improved", look: { ...DEFAULT_LOOK, contrast: 0.7 } });
    expect(savedLook("v1")).toEqual({ mode: "improved", look: { ...DEFAULT_LOOK, contrast: 0.7 } });
    expect(savedLook("v2")).toEqual({ mode: "original", look: DEFAULT_LOOK });
    saveLook("v1", null);
    expect(savedLook("v1").mode).toBe("original");
  });

  it("catches the middle lightly and lets keyboard steps pass it both ways", () => {
    expect(caught(0.45, 0.49)).toBe(0.5);
    expect(caught(0.6, 0.515)).toBe(0.5);
    expect(caught(0.5, 0.51)).toBe(0.51); // away from the middle: never caught
    expect(caught(0.5, 0.49)).toBe(0.49);
    expect(caught(0.3, 0.47)).toBe(0.47); // outside the catch
    // keyboard: 0.47 -> ... -> 0.53 and back, one step of 0.01 at a time
    let v = 0.47;
    const up: number[] = [];
    for (let i = 0; i < 6; i++) up.push((v = caught(v, Number((v + 0.01).toFixed(2)))));
    expect(up).toEqual([0.5, 0.51, 0.52, 0.53, 0.54, 0.55]); // 0.48 is within the catch
    const down: number[] = [];
    for (let i = 0; i < 6; i++) down.push((v = caught(v, Number((v - 0.01).toFixed(2)))));
    expect(down).toEqual([0.54, 0.53, 0.5, 0.49, 0.48, 0.47]);
  });

  it("colours the three middle sliders from the middle to the dot, Noise from the left", () => {
    expect(centredFill(0.3)).toEqual({ "--a": "30%", "--b": "50%" });
    expect(centredFill(0.8)).toEqual({ "--a": "50%", "--b": "80%" });
    const page = html("improved", { ...DEFAULT_LOOK, brightness: 0.7 });
    expect(page.match(/class="sv-middle"/g)).toHaveLength(3);
    expect(page.match(/sv-range sv-centred/g)).toHaveLength(3);
    expect(page).toContain('id="pv-noise" class="sv-range"');
  });

  it("does not hold Post while improved pictures reload; a new picture or crop still waits", () => {
    const key = (look: string) => (id: string) => `${id}||0|${look}`;
    const shot = (id: string) => `${id}||0`;
    const loaded: Record<string, "ok" | "failed"> = { "f1||0|": "ok", "shot:f1||0": "ok" };
    expect(picturesWaiting(["f1"], loaded, key("0.7,0.5,0.5,0"), shot)).toBe(0); // slider reload
    expect(picturesWaiting(["f1", "f2"], loaded, key(""), shot)).toBe(1);      // newly chosen f2
    const cropped = (id: string) => `${id}|0.1,0.1,0.9,0.9|0`;
    expect(picturesWaiting(["f1"], loaded, (id) => `${cropped(id)}|`, cropped)).toBe(1); // new crop
  });

  it("sends crops rounded exactly as the picture address asks for them", () => {
    const crop: [number, number, number, number] = [0.123456, 0.2, 0.987654, 0.99995];
    const asked = photoUrl("v1", "f1", crop).split("crop=")[1].split(",").map(Number);
    expect(sentCrop(crop)).toEqual(asked);
    expect(sentCrop(crop)).toEqual([0.1235, 0.2, 0.9877, 1]);
  });

  it("changes the picture address only after the hand rests", () => {
    vi.useFakeTimers();
    try {
      const seen: string[] = [];
      const settle = new Settle<string>(SETTLE_MS);
      settle.push(photoUrl("v1", "f1", null, { ...DEFAULT_LOOK, brightness: 0.7 }), (v) => seen.push(v));
      vi.advanceTimersByTime(SETTLE_MS - 1);
      expect(seen).toEqual([]);
      vi.advanceTimersByTime(1);
      expect(seen[0]).toContain("brightness=0.70");
    } finally {
      vi.useRealTimers();
    }
  });
});
