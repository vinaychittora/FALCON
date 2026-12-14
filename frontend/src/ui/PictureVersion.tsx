// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import type { CSSProperties } from "react";
import { DEFAULT_LOOK, lookNeutral, type PictureLook, type SoundMode } from "../api/inaturalist";

type Slider = {
  key: keyof PictureLook;
  label: string;
  help: string;
  words: [string, string, string];
};
/** The four sliders: plain names, one short line of help each (one line at 390). */
export const PICTURE_SLIDERS: Slider[] = [
  { key: "brightness", label: "Brightness", help: "Darker to brighter.", words: ["darkest", "unchanged", "brightest"] },
  { key: "contrast", label: "Contrast", help: "Flatter to stronger.", words: ["flattest", "unchanged", "strongest"] },
  { key: "highlights", label: "Highlights", help: "Bright parts darker or lighter.", words: ["darkest", "unchanged", "lightest"] },
  { key: "noise", label: "Noise", help: "Grain smoothed out.", words: ["none smoothed", "", "most smoothed"] },
];

/** How close to the middle a slider is caught there, so "unchanged" is easy to hit. */
export const MIDDLE_CATCH = 0.02;
/** A light catch at the middle: a move that comes nearer the middle and lands within
 * MIDDLE_CATCH of it becomes the middle; a move away from the middle is never caught, so
 * keyboard steps pass the middle in both directions. */
export function caught(previous: number, next: number): number {
  const before = Math.abs(previous - 0.5), after = Math.abs(next - 0.5);
  return after <= MIDDLE_CATCH + 1e-9 && after < before ? 0.5 : next;
}
/** The coloured part of a slider that starts in the middle: from the middle to the dot. */
export function centredFill(value: number): CSSProperties {
  return { "--a": `${Math.min(value, 0.5) * 100}%`, "--b": `${Math.max(value, 0.5) * 100}%` } as CSSProperties;
}

/** Original | Improved for all chosen pictures of this post and, for Improved, four sliders
 * in the sound panel's look and one Reset. What the sliders show is what Post sends. */
export default function PictureVersion({
  mode,
  look,
  onMode,
  onLook,
}: {
  mode: SoundMode;
  look: PictureLook;
  onMode: (mode: SoundMode) => void;
  onLook: (look: PictureLook) => void;
}) {
  const valueText = (s: Slider, v: number) => {
    if (s.key === "noise") return v <= 0.02 ? s.words[0] : v >= 0.98 ? s.words[2] : `${Math.round(v * 100)} %`;
    if (Math.abs(v - 0.5) <= 0.02) return s.words[1];
    return v <= 0.02 ? s.words[0] : v >= 0.98 ? s.words[2] : `${Math.round((v - 0.5) * 200)} %`;
  };
  return (
    <div className="sound-version picture-version">
      <div className="segmented sv-switch" role="group" aria-label="Pictures to see and post">
        {(["original", "improved"] as const).map((value) => (
          <button key={value} type="button" aria-pressed={mode === value} onClick={() => onMode(value)}>
            {value === "original" ? "Original" : "Improved"}
          </button>
        ))}
      </div>
      {mode === "improved" && (
        <div className="sv-sliders">
          {PICTURE_SLIDERS.map((s) => {
            const centred = s.key !== "noise";
            const input = (
              <input
                id={`pv-${s.key}`}
                className={`sv-range${centred ? " sv-centred" : ""}`}
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={look[s.key]}
                aria-describedby={`pv-${s.key}-help`}
                aria-valuetext={valueText(s, look[s.key])}
                style={centred ? centredFill(look[s.key]) : ({ "--v": `${look[s.key] * 100}%` } as CSSProperties)}
                onChange={(event) => {
                  const next = Number(event.target.value);
                  onLook({ ...look, [s.key]: centred ? caught(look[s.key], next) : next });
                }}
              />
            );
            return (
              <div className="sv-row" key={s.key}>
                <label className="sv-label" htmlFor={`pv-${s.key}`}>
                  {s.label}
                </label>
                {centred ? <span className="sv-middle">{input}</span> : input}
                <span className="sv-help" id={`pv-${s.key}-help`}>
                  {s.help}
                </span>
              </div>
            );
          })}
          <div className="sv-foot">
            <button type="button" className="sv-reset" disabled={lookNeutral(look)} onClick={() => onLook({ ...DEFAULT_LOOK })}>
              Reset
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
