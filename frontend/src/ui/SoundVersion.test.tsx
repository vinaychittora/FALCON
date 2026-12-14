// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  changedVersion,
  DEFAULT_IMPROVE,
  hzToPitch,
  pitchToHz,
  postedSound,
  savedSoundVersion,
  saveSoundVersion,
  sentImprove,
  soundUrl,
  speechLine,
  spectrogramUrl,
  type SoundImprove,
  type SoundMode,
  type VisitSound,
  latchVoices,
  voicesStart,
} from "../api/inaturalist";
import SoundTrim, { heardImprove, PREPARE_LIMIT_MS, pitchTop, preparingOver } from "./SoundTrim";
import { SETTLE_MS, Settle, startImprove } from "./SoundVersion";

const SOUND: VisitSound = {
  kind: "audio",
  evidence_id: "s1",
  window: [0, 10],
  heard: [{ start: 4, end: 5, confidence: 0.8 }],
  trim: [1, 8],
  include: true,
  speech: [[2, 3]],
  note: null,
};

const html = (mode: SoundMode, improve: SoundImprove = DEFAULT_IMPROVE, sound: VisitSound = SOUND) =>
  renderToStaticMarkup(
    <SoundTrim
      encounterId="v1"
      sound={sound}
      include
      trim={[1, 8]}
      onInclude={() => {}}
      onTrim={() => {}}
      mode={mode}
      improve={improve}
      onMode={() => {}}
      onImprove={() => {}}
    />,
  );

const attr = (url: string) => url.replace(/&/g, "&amp;");

describe("Improved sound on the posting page", () => {
  beforeEach(() => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => store.set(key, value),
      removeItem: (key: string) => store.delete(key),
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("plays and pictures the original exactly as before when Original is chosen", () => {
    const page = html("original");
    expect(page).toContain(`src="${attr(soundUrl("v1", 1, 8))}"`);
    expect(page).toContain(`src="${attr(spectrogramUrl("v1"))}"`);
    expect(page).not.toContain("improved=true");
    expect(page).toContain('aria-pressed="true">Original');
    expect(page).not.toContain("sv-sliders");
    expect(page).toContain("FALCON silenced 1 speech stretch.");
  });

  it("shows four named sliders, one Reset, and the improved sound and picture for Improved", () => {
    const page = html("improved");
    expect(page).toContain('aria-pressed="true">Improved');
    for (const name of ["Loudness", "Noise", "Pitch range", "Voices"]) expect(page).toContain(`>${name}<`);
    expect(page.match(/class="sv-help"/g)).toHaveLength(4);
    expect(page.match(/>Reset</g)).toHaveLength(1);
    expect(page).toContain(
      "improved=true&amp;loudness=0.50&amp;noise=0.50&amp;low_hz=250&amp;high_hz=24000&amp;voices=0.50&amp;voices_on=true",
    );
    expect(page).toContain(
      "Speech heard in 1 stretch. Voices are turned down over the whole recording, not silenced. Listen before you post.",
    );
    expect(page).toContain('aria-label="Lowest sounds kept"');
  });

  it("keeps the unchecked wording when nothing checked the sound", () => {
    const unchecked = { ...SOUND, speech: null, note: "FALCON has not checked this sound for voices. Listen to it before you post." };
    expect(speechLine(unchecked, [1, 8], "improved")).toBe(unchecked.note);
    expect(html("improved", DEFAULT_IMPROVE, unchecked)).not.toContain("sound-trim-speech");
  });

  it("dims what the pitch range cuts on the sound picture", () => {
    expect(pitchTop(8000)).toBe(0);
    expect(pitchTop(2000)).toBe(75);
    const page = html("improved", { ...DEFAULT_IMPROVE, high_hz: 4000 });
    expect(page.match(/sound-trim-cut/g)).toHaveLength(2);
    expect(html("improved").match(/sound-trim-cut/g)).toHaveLength(1); // top open: only the low cut
  });

  it("maps the pitch handles on a log scale with an open top", () => {
    expect(pitchToHz(0)).toBe(50);
    expect(pitchToHz(1)).toBe(24000);
    expect(Math.round(pitchToHz(hzToPitch(250)))).toBe(250);
    expect(hzToPitch(24000)).toBe(1);
  });

  it("starts with Original and remembers the owner's choice and sliders in this browser", () => {
    expect(savedSoundVersion()).toEqual({ mode: "original", improve: DEFAULT_IMPROVE });
    saveSoundVersion("improved", { ...DEFAULT_IMPROVE, loudness: 0.8 });
    expect(savedSoundVersion()).toEqual({ mode: "improved", improve: { ...DEFAULT_IMPROVE, loudness: 0.8 } });
    localStorage.setItem("falcon.posting.soundVersion", "{bad");
    expect(savedSoundVersion().mode).toBe("original");
  });

  it("sends the values rounded as the preview asked for them", () => {
    const odd = { loudness: 0.4567, noise: 0.1234, low_hz: 251.6, high_hz: 9000.4, voices: 0.333, voices_on: false };
    expect(sentImprove(odd)).toEqual({ loudness: 0.46, noise: 0.12, low_hz: 252, high_hz: 9000, voices: 0.33, voices_on: false });
    expect(spectrogramUrl("v1", odd)).toContain("loudness=0.46&noise=0.12&low_hz=252&high_hz=9000&voices=0.33&voices_on=false");
  });

  it("keeps Original when a slider moved just before it, inside the rest", () => {
    vi.useFakeTimers();
    try {
      let version = { mode: "improved" as SoundMode, improve: DEFAULT_IMPROVE };
      const settle = new Settle<string>(SETTLE_MS);
      let address = JSON.stringify(version.improve);
      // A slider move: the page state changes at once, only the address waits.
      version = changedVersion(version, { improve: { ...DEFAULT_IMPROVE, loudness: 0.8 } });
      settle.push(JSON.stringify(version.improve), (key) => (address = key));
      vi.advanceTimersByTime(100);
      version = changedVersion(version, { mode: "original" });
      vi.advanceTimersByTime(SETTLE_MS);
      expect(version.mode).toBe("original");
      expect(version.improve.loudness).toBe(0.8);
      expect(JSON.parse(address).loudness).toBe(0.8);
    } finally {
      vi.useRealTimers();
    }
  });

  it("posts the values the sliders show, also right after a move", () => {
    const moved = changedVersion({ mode: "improved", improve: DEFAULT_IMPROVE }, { improve: { ...DEFAULT_IMPROVE, voices: 0.25 } });
    expect(postedSound(true, { include: true, trim: [1, 8] }, moved)).toEqual({
      start: 1,
      end: 8,
      improve: sentImprove({ ...DEFAULT_IMPROVE, voices: 0.25 }),
    });
    expect(postedSound(true, { include: true, trim: [1, 8] }, { ...moved, mode: "original" })).toEqual({ start: 1, end: 8 });
    expect(postedSound(true, { include: false, trim: [1, 8] }, moved)).toBeNull();
  });

  it("changes the preview address only after the rest", () => {
    vi.useFakeTimers();
    try {
      const seen: string[] = [];
      const settle = new Settle<string>(SETTLE_MS);
      settle.push("a", (v) => seen.push(v));
      vi.advanceTimersByTime(SETTLE_MS - 1);
      settle.push("b", (v) => seen.push(v));
      vi.advanceTimersByTime(SETTLE_MS - 1);
      expect(seen).toEqual([]);
      vi.advanceTimersByTime(1);
      expect(seen).toEqual(["b"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("ends Preparing when the browser parks the sound before the first Play, and after 10 s at most", () => {
    const base = { picture: true, player: true, waitedMs: 0 };
    expect(preparingOver({ ...base, sound: null })).toBe(false);
    expect(preparingOver({ ...base, sound: "parked" })).toBe(true);
    expect(preparingOver({ ...base, sound: "failed" })).toBe(true);
    expect(preparingOver({ ...base, picture: false, sound: "loaded" })).toBe(false);
    expect(preparingOver({ ...base, picture: false, sound: null, waitedMs: PREPARE_LIMIT_MS })).toBe(true);
    expect(PREPARE_LIMIT_MS).toBe(10_000);
  });

  it("puts the player right under the sound picture, before the trim fields and the switch", () => {
    for (const mode of ["original", "improved"] as const) {
      const page = html(mode);
      const at = (needle: string) => page.indexOf(needle);
      expect(at("sound-trim-view")).toBeGreaterThan(-1);
      expect(at("<audio")).toBeGreaterThan(at("sound-trim-handle"));
      expect(at("<audio")).toBeLessThan(at("sound-trim-fields"));
      expect(at("sound-trim-fields")).toBeLessThan(at("sv-switch"));
      if (mode === "improved") expect(at("sv-switch")).toBeLessThan(at("sv-reset"));
    }
  });

  it("keeps each help line short", () => {
    const helps = [...html("improved").matchAll(/class="sv-help"[^>]*>([^<]*)</g)].map((m) => m[1]);
    expect(helps).toEqual([
      "Quieter to louder.",
      "Steady background noise taken out.",
      "Outside the two handles is cut.",
      "Turned down over the whole recording.",
    ]);
    const off = [...html("improved", { ...DEFAULT_IMPROVE, voices_on: false }).matchAll(/class="sv-help"[^>]*>([^<]*)</g)];
    expect(off[3][1]).toBe("Left as recorded.");
  });

  it("starts the Voices switch by the speech check: on with speech or unchecked, off without", () => {
    expect(voicesStart(SOUND)).toBe(true);
    expect(voicesStart({ speech: null })).toBe(true);
    expect(voicesStart({ speech: [] })).toBe(false);
    // Reset returns to the record's start; with no speech that is Voices off.
    const quiet = { ...SOUND, speech: [] as [number, number][] };
    expect(html("improved", { ...DEFAULT_IMPROVE, voices_on: false }, quiet)).toMatch(/class="sv-reset" disabled=""/);
    expect(html("improved", { ...DEFAULT_IMPROVE, voices_on: true }, quiet)).not.toMatch(/class="sv-reset" disabled=""/);
  });

  it("starts the Voices switch by speech inside the chosen part, so the switch and the line agree", () => {
    // SOUND has speech at 2-3 s.
    const inside = latchVoices(null, "v1", SOUND, [1, 8]);
    expect(inside).toEqual({ id: "v1", on: true });
    expect(speechLine(SOUND, [1, 8], "improved", inside.on)).toMatch(/^Speech heard in 1 stretch\. Voices are turned down/);
    // Opened with the speech outside the chosen part: off, and the line says no speech.
    const outside = latchVoices(null, "v1", SOUND, [4, 8]);
    expect(outside.on).toBe(false);
    expect(speechLine(SOUND, [4, 8], "improved", outside.on)).toBe("FALCON found no speech in this sound. Listen before you post.");
    // Not checked: on.
    expect(latchVoices(null, "v1", { speech: null }, [4, 8]).on).toBe(true);
  });

  it("never flips the switch when the trim moves afterwards; Reset sets it by the part chosen then", () => {
    const opened = latchVoices(null, "v1", SOUND, [4, 8]);
    // The owner widens the trim over the speech stretch: the latch stays, the line says so.
    const widened = latchVoices(opened, "v1", SOUND, [1, 8]);
    expect(widened).toBe(opened);
    expect(widened.on).toBe(false);
    expect(speechLine(SOUND, [1, 8], "improved", widened.on)).toBe(
      "Speech heard in 1 stretch and posted as recorded. Listen before you post.",
    );
    // Reset now: the part chosen at this moment holds speech, so Voices on; Reset is offered.
    expect(startImprove(voicesStart(SOUND, [1, 8]))).toEqual({ ...DEFAULT_IMPROVE, voices_on: true });
    expect(html("improved", { ...DEFAULT_IMPROVE, voices_on: false })).not.toMatch(/class="sv-reset" disabled=""/);
    // Reset with the trim back outside the speech: off.
    expect(startImprove(voicesStart(SOUND, [4, 8])).voices_on).toBe(false);
    // Another record starts anew.
    expect(latchVoices(opened, "v2", SOUND, [1, 8])).toEqual({ id: "v2", on: true });
  });

  it("lets the Voices switch act at once while the sliders keep their rest", () => {
    const rested = { ...DEFAULT_IMPROVE, loudness: 0.3 };
    const now = { ...DEFAULT_IMPROVE, loudness: 0.9, voices_on: false };
    expect(heardImprove(now, rested)).toEqual({ ...DEFAULT_IMPROVE, loudness: 0.3, voices_on: false });
    expect(heardImprove(null, rested)).toBeNull();
  });

  it("keeps the other wording of the speech line in place, unseen, so a tap moves nothing", () => {
    const page = html("improved");
    expect(page).toContain(
      '<span class="speech-line-other" aria-hidden="true">Speech heard in 1 stretch and posted as recorded. Listen before you post.</span>',
    );
    expect(html("original")).not.toContain("speech-line-other");
  });

  it("speaks the Voices slider's ends without units", () => {
    const left = html("improved", { ...DEFAULT_IMPROVE, voices: 0 }).match(/<input id="sv-voices"[^>]*>/)?.[0] ?? "";
    expect(left).toContain('aria-valuetext="a little"');
    expect(left).not.toMatch(/dB/);
  });

  it("puts the Voices switch in the row after the help line, not on the label line", () => {
    const row = html("improved").match(/<div class="sv-row sv-has-toggle">[\s\S]*?<\/label><\/div>/)?.[0] ?? "";
    expect(row.indexOf('class="sv-help"')).toBeGreaterThan(-1);
    expect(row.indexOf('class="sv-toggle"')).toBeGreaterThan(row.indexOf('class="sv-help"'));
    expect(row).not.toContain("sv-label-line");
  });

  it("dims and locks the Voices slider when the switch is off, keeping its position and row", () => {
    const on = html("improved", { ...DEFAULT_IMPROVE, voices: 0.7 });
    const off = html("improved", { ...DEFAULT_IMPROVE, voices: 0.7, voices_on: false });
    const toggle = (page: string) => page.match(/<input type="checkbox" role="switch"[^>]*>/)?.[0] ?? "";
    expect(toggle(on)).toContain('checked=""');
    expect(toggle(off)).not.toBe("");
    expect(toggle(off)).not.toContain('checked=""');
    const slider = off.match(/<input id="sv-voices"[^>]*>/)?.[0] ?? "";
    expect(slider).toContain('disabled=""');
    expect(slider).toContain('value="0.7"');
    expect(off).toContain("sv-row sv-has-toggle sv-off");
    expect(on).toContain('aria-label="Turn down voices"');
  });

  it("words the speech line after the Voices switch in Improved, and keeps Original as it was", () => {
    expect(speechLine(SOUND, [1, 8], "improved", false)).toBe(
      "Speech heard in 1 stretch and posted as recorded. Listen before you post.",
    );
    expect(speechLine({ ...SOUND, speech: [[2, 3], [5, 6]] }, [1, 8], "improved", true)).toBe(
      "Speech heard in 2 stretches. Voices are turned down over the whole recording, not silenced. Listen before you post.",
    );
    expect(speechLine({ ...SOUND, speech: [] }, [1, 8], "improved", true)).toBe(
      "FALCON found no speech in this sound. Listen before you post.",
    );
    expect(speechLine(SOUND, [1, 8])).toBe("FALCON silenced 1 speech stretch. Listen before you post.");
  });

  it("does not store the Voices switch, and starts a Voices position stored before version 2 anew", () => {
    saveSoundVersion("improved", { ...DEFAULT_IMPROVE, voices: 0.8, voices_on: false });
    const stored = JSON.parse(localStorage.getItem("falcon.posting.soundVersion") ?? "{}") as {
      improve: Record<string, unknown>;
    };
    expect("voices_on" in stored.improve).toBe(false);
    expect(savedSoundVersion().improve).toEqual({ ...DEFAULT_IMPROVE, voices: 0.8 });
    localStorage.setItem(
      "falcon.posting.soundVersion",
      JSON.stringify({ mode: "improved", improve: { ...DEFAULT_IMPROVE, loudness: 0.7, voices: 1 } }),
    );
    expect(savedSoundVersion()).toEqual({ mode: "improved", improve: { ...DEFAULT_IMPROVE, loudness: 0.7 } });
  });
});
