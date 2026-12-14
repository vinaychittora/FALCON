// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { type CSSProperties, type ReactNode, useEffect, useState } from "react";
import {
  DEFAULT_IMPROVE,
  hzToPitch,
  pitchToHz,
  type SoundImprove,
  type SoundMode,
} from "../api/inaturalist";

/** How long the sound waits after the last slider move before a new version is prepared. */
export const SETTLE_MS = 350;

/** A value that follows another once it has rested for `ms`: each push cancels the one
 * before. Only the value is held; no stored callback outlives a newer push. */
export class Settle<T> {
  private timer: ReturnType<typeof setTimeout> | undefined;
  constructor(private ms: number) {}
  push(value: T, apply: (value: T) => void): void {
    this.cancel();
    this.timer = setTimeout(() => apply(value), this.ms);
  }
  cancel(): void {
    if (this.timer !== undefined) clearTimeout(this.timer);
    this.timer = undefined;
  }
}

/** The slider values the sound and picture addresses use: they follow the sliders after
 * SETTLE_MS of rest (the sliders themselves, the dimming and Post follow at once). */
export function useSettledImprove(improve: SoundImprove): SoundImprove {
  return useSettled(improve);
}

/** Any plain value (slider positions) as it was SETTLE_MS after the hand last moved. */
export function useSettled<T>(value: T): T {
  const key = JSON.stringify(value);
  const [settled, setSettled] = useState(key);
  const [settle] = useState(() => new Settle<string>(SETTLE_MS));
  useEffect(() => {
    if (settled !== key) settle.push(key, setSettled);
    return () => settle.cancel();
  }, [key, settled, settle]);
  return JSON.parse(settled) as T;
}

/** Where Reset puts the sliders: the start values, and the Voices switch as the chosen
 * part's speech check sets it at that moment. */
export const startImprove = (voicesOn: boolean): SoundImprove => ({ ...DEFAULT_IMPROVE, voices_on: voicesOn });

/** Original | Improved at the sound player and, for Improved, four sliders: plain names,
 * one line of help each, one Reset. What the sliders show is what Post sends. */
export default function SoundVersion({
  mode,
  improve,
  onMode,
  onImprove,
  voicesStart = true,
  withSwitch = true,
}: {
  mode: SoundMode;
  improve: SoundImprove;
  onMode: (mode: SoundMode) => void;
  onImprove: (improve: SoundImprove) => void;
  /** Where the Voices switch starts for this record (its speech check); Reset returns there. */
  voicesStart?: boolean;
  /** Review has its own Original | Clean | Improved: the sliders only. */
  withSwitch?: boolean;
}) {
  // Slider positions follow the hand at once; the sound follows when the hand rests.
  // Every move goes to the page at once: the sliders, the dimming and Post agree.
  const draft = improve;
  const move = (next: SoundImprove) => onImprove(next);
  const low = hzToPitch(draft.low_hz);
  const high = hzToPitch(draft.high_hz);
  const start = startImprove(voicesStart);
  const isDefault = (Object.keys(start) as (keyof SoundImprove)[]).every((key) => draft[key] === start[key]);
  const one = (
    key: "loudness" | "noise" | "voices",
    label: string,
    help: string,
    words: [string, string],
    toggle?: ReactNode,
    off = false,
  ) => (
    <div className={`sv-row${toggle ? " sv-has-toggle" : ""}${off ? " sv-off" : ""}`}>
      <label className="sv-label" htmlFor={`sv-${key}`}>
        {label}
      </label>
      <input
        id={`sv-${key}`}
        className="sv-range"
        type="range"
        min={0}
        max={1}
        step={0.01}
        value={draft[key]}
        disabled={off}
        aria-describedby={`sv-${key}-help`}
        aria-valuetext={draft[key] <= 0.02 ? words[0] : draft[key] >= 0.98 ? words[1] : `${Math.round(draft[key] * 100)} %`}
        style={{ "--v": `${draft[key] * 100}%` } as CSSProperties}
        onChange={(event) => move({ ...draft, [key]: Number(event.target.value) })}
      />
      <span className="sv-help" id={`sv-${key}-help`}>
        {help}
      </span>
      {toggle}
    </div>
  );
  // The Voices switch: under the word Voices, level with the help line, well clear of the
  // slider; it lies over the row, so the row keeps its height, on or off.
  const voicesToggle = (
    <label className="sv-toggle">
      <input
        type="checkbox"
        role="switch"
        checked={draft.voices_on}
        aria-label="Turn down voices"
        onChange={(event) => move({ ...draft, voices_on: event.target.checked })}
      />
      <span className="sv-toggle-track" aria-hidden="true" />
    </label>
  );
  return (
    <div className="sound-version">
      {withSwitch && <div className="segmented sv-switch" role="group" aria-label="Sound to hear and post">
        {(["original", "improved"] as const).map((value) => (
          <button
            key={value}
            type="button"
            aria-pressed={mode === value}
            onClick={() => onMode(value)}
          >
            {value === "original" ? "Original" : "Improved"}
          </button>
        ))}
      </div>}
      {mode === "improved" && (
        <div className="sv-sliders">
          {one("loudness", "Loudness", "Quieter to louder.", ["quietest", "loudest"])}
          {one("noise", "Noise", "Steady background noise taken out.", ["none taken out", "most taken out"])}
          <div className="sv-row">
            <span className="sv-label" id="sv-pitch-label">
              Pitch range
            </span>
            <div className="sv-pitch" role="group" aria-labelledby="sv-pitch-label" aria-describedby="sv-pitch-help">
              <span className="sv-track" aria-hidden="true" />
              <span
                className="sv-fill"
                aria-hidden="true"
                style={{
                  left: `calc(22px + ${low} * (100% - 44px))`,
                  width: `calc(${Math.max(0, high - low)} * (100% - 44px))`,
                }}
              />
              <input
                className="sv-range sv-handle"
                type="range"
                aria-label="Lowest sounds kept"
                aria-valuetext={`about ${Math.round(draft.low_hz)} hertz`}
                min={0}
                max={1}
                step={0.005}
                value={low}
                onChange={(event) => {
                  const position = Math.min(Number(event.target.value), high - 0.05);
                  move({ ...draft, low_hz: Math.round(pitchToHz(position)) });
                }}
              />
              <input
                className="sv-range sv-handle"
                type="range"
                aria-label="Highest sounds kept"
                aria-valuetext={high >= 1 ? "open, nothing cut at the top" : `about ${Math.round(draft.high_hz)} hertz`}
                min={0}
                max={1}
                step={0.005}
                value={high}
                onChange={(event) => {
                  const position = Math.max(Number(event.target.value), low + 0.05);
                  move({ ...draft, high_hz: Math.round(pitchToHz(position)) });
                }}
              />
            </div>
            <span className="sv-help" id="sv-pitch-help">
              Outside the two handles is cut.
            </span>
          </div>
          {one(
            "voices",
            "Voices",
            draft.voices_on ? "Turned down over the whole recording." : "Left as recorded.",
            ["a little", "removed"],
            voicesToggle,
            !draft.voices_on,
          )}
          <div className="sv-foot">
            <button type="button" className="sv-reset" disabled={isDefault} onClick={() => move({ ...start })}>
              Reset
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
