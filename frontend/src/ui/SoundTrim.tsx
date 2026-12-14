// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { useEffect, useRef, useState } from "react";
import { startTask } from "../api/activity";
import {
  clampTrim,
  DEFAULT_IMPROVE,
  SOUND_MAX_S,
  soundUrl,
  speechLine,
  spectrogramUrl,
  type SoundImprove,
  type SoundMode,
  type VisitSound,
  voicesStart,
} from "../api/inaturalist";
import { useMediaClock } from "../components/EvidencePlayer";
import SoundVersion, { useSettledImprove } from "./SoundVersion";

/** The status line gives up on a version after this long, whatever the browser says. */
export const PREPARE_LIMIT_MS = 10_000;
/** The sound element's state for one address: loaded, parked by the browser before the
 * first Play (suspend: iPhone Safari loads nothing until then), or failed. */
export type SoundState = "loaded" | "parked" | "failed";
/** Whether "Preparing the improved sound…" is over: the picture has loaded and the sound
 * (when there is a player) has loaded, been parked or failed; or the limit has passed. */
export function preparingOver(o: { picture: boolean; sound: SoundState | null; player: boolean; waitedMs: number }): boolean {
  if (o.waitedMs >= PREPARE_LIMIT_MS) return true;
  return o.picture && (!o.player || o.sound !== null);
}

/** What the player and the sound picture ask for: the sliders as they were when the hand
 * last rested, and the Voices switch as it is now: a tap acts at once, like Original |
 * Improved (NOTE 223). Null for Original. */
export function heardImprove(live: SoundImprove | null, settled: SoundImprove): SoundImprove | null {
  return live ? { ...settled, voices_on: live.voices_on } : null;
}

/** The sound picture shows 0 to 8 kHz, bottom to top: where a pitch lies, from the top. */
export const SPECTROGRAM_TOP_HZ = 8000;
export function pitchTop(hz: number): number {
  return Math.min(100, Math.max(0, (1 - hz / SPECTROGRAM_TOP_HZ) * 100));
}

/** Where the trimmed sound is playing, in seconds of the visit's window: the player plays
 * only the trimmed part, so its 0 s is the trim's start. Null before it has started. */
export function trimPlayAt(trimStart: number, trimEnd: number, current: number, started: boolean): number | null {
  if (!started) return null;
  return Math.min(trimEnd, trimStart + Math.max(0, current));
}

/** The visit's sound with two trim handles; the chosen part is what gets posted. */
export default function SoundTrim({
  encounterId,
  sound,
  include,
  trim,
  onInclude,
  onTrim,
  mode = "original",
  improve,
  onMode,
  onImprove,
}: {
  encounterId: string;
  sound: VisitSound;
  include: boolean;
  trim: [number, number];
  onInclude: (value: boolean) => void;
  onTrim: (value: [number, number]) => void;
  /** Original (today's copy) or Improved with the owner's sliders: what the owner hears and Post sends. */
  mode?: SoundMode;
  improve?: SoundImprove;
  onMode?: (mode: SoundMode) => void;
  onImprove?: (improve: SoundImprove) => void;
}) {
  // The sliders' values at once (dimming); the addresses follow when the hand rests.
  const live = mode === "improved" && improve ? improve : null;
  const settled = useSettledImprove(improve ?? DEFAULT_IMPROVE);
  const improved = heardImprove(live, settled);
  const [w0, w1] = sound.window;
  const span = Math.max(0.01, w1 - w0);
  const pct = (t: number) => `${((t - w0) / span) * 100}%`;
  const set = (value: number, which: "start" | "end") =>
    onTrim(
      clampTrim(which === "start" ? [value, trim[1]] : [trim[0], value], sound.window, which),
    );
  const player = useRef<HTMLAudioElement>(null);
  const src = soundUrl(encounterId, trim[0], trim[1], improved);
  const picture = spectrogramUrl(encounterId, improved);
  const clock = useMediaClock(player, include ? src : "");
  // While a new improved version is prepared, the app's status line says so; it ends when
  // the picture is in and the sound loaded, was parked or failed, and after 10 s at most.
  const [ready, setReady] = useState<{ picture: string; sound: string; state: SoundState | null; gaveUp: string }>(
    { picture: "", sound: "", state: null, gaveUp: "" },
  );
  const versionKey = `${picture}|${src}`;
  const preparing =
    !!improved &&
    ready.gaveUp !== versionKey &&
    !preparingOver({
      picture: ready.picture === picture,
      sound: ready.sound === src ? ready.state : null,
      player: include,
      waitedMs: 0,
    });
  useEffect(() => {
    if (!preparing) return;
    const done = startTask("Preparing the improved sound…");
    const limit = setTimeout(() => setReady((value) => ({ ...value, gaveUp: versionKey })), PREPARE_LIMIT_MS);
    return () => {
      clearTimeout(limit);
      done();
    };
  }, [preparing, versionKey]);
  const soundIs = (state: SoundState) => () => setReady((value) => ({ ...value, sound: src, state }));
  const playAt = include
    ? trimPlayAt(trim[0], trim[1], clock.current, clock.playing || clock.current > 0)
    : null;
  const heardText = sound.heard.length
    ? `BirdNET heard it at ${sound.heard.map((h) => `${(h.start - w0).toFixed(0)} s`).join(", ")}`
    : "BirdNET did not hear this species during the visit";
  return (
    <div className="sound-trim">
      <label className="switch-row">
        <input
          type="checkbox"
          checked={include}
          onChange={(event) => onInclude(event.target.checked)}
        />
        <span>
          Include sound ({sound.kind === "video" ? "from the visit recording" : "sound record"}) ·{" "}
          {heardText}
        </span>
      </label>
      <p className="sound-trim-note">
        The trimmed sound is added to the same observation as the pictures: one post with
        the pictures and this one sound.
      </p>
      <p className="sound-trim-note" role="note">
        {/* The line for the other switch position stays in place, unseen: a tap on Voices
            never moves the page under a finger. */}
        <strong className="speech-line">
          <span>{speechLine(sound, trim, improved ? "improved" : "original", live?.voices_on ?? true)}</span>
          {improved && (
            <span className="speech-line-other" aria-hidden="true">
              {speechLine(sound, trim, "improved", !(live?.voices_on ?? true))}
            </span>
          )}
        </strong>
        {sound.already_cut && " Voices in this older record were already silenced when it was saved."}
      </p>
      <div className={`sound-trim-view${include ? "" : " off"}`}>
        <img
          className="spec-gray"
          src={picture}
          alt={improved ? "Spectrogram of the improved sound" : "Spectrogram of the visit's sound"}
          onLoad={() => setReady((value) => ({ ...value, picture }))}
          onError={() => setReady((value) => ({ ...value, picture }))}
        />
        {live && live.high_hz < SPECTROGRAM_TOP_HZ && (
          <span className="sound-trim-cut" aria-hidden="true" style={{ top: 0, height: `${pitchTop(live.high_hz)}%` }} />
        )}
        {live && (
          <span className="sound-trim-cut" aria-hidden="true" style={{ top: `${pitchTop(live.low_hz)}%`, bottom: 0 }} />
        )}
        {sound.heard.map((h) => (
          <span
            key={`${h.start}-${h.end}`}
            className="sound-trim-heard"
            style={{ left: pct(h.start), width: `calc(${pct(h.end)} - ${pct(h.start)})` }}
          />
        ))}
        {(sound.speech ?? []).map(([a, b]) => (
          <span
            key={`speech-${a}-${b}`}
            className="sound-trim-speech"
            title={improved ? "Speech: voices turned down in what is posted" : "Speech: silenced in what is posted"}
            style={{ left: pct(a), width: `calc(${pct(b)} - ${pct(a)})` }}
          />
        ))}
        <span
          className="sound-trim-chosen"
          style={{ left: pct(trim[0]), width: `calc(${pct(trim[1])} - ${pct(trim[0])})` }}
        />
        {playAt !== null && (
          <span className="spec-playhead" aria-hidden="true" style={{ left: pct(playAt) }} />
        )}
        <input
          type="range"
          className="sound-trim-handle"
          aria-label="Start of the sound"
          min={w0}
          max={w1}
          step={0.1}
          value={trim[0]}
          disabled={!include}
          onChange={(event) => set(Number(event.target.value), "start")}
        />
        <input
          type="range"
          className="sound-trim-handle"
          aria-label="End of the sound"
          min={w0}
          max={w1}
          step={0.1}
          value={trim[1]}
          disabled={!include}
          onChange={(event) => set(Number(event.target.value), "end")}
        />
      </div>
      {/* The player right under the sound picture: on a phone, play, pause and seek stay in
          view while the trim and the sliders are worked. Its box keeps its height while a
          new version loads. */}
      {include && (
        <audio
          key={improved ? src : `${trim[0]}-${trim[1]}`}
          ref={player}
          className="sound-trim-player"
          controls
          preload={improved ? "auto" : "none"}
          src={src}
          onLoadedData={soundIs("loaded")}
          onSuspend={soundIs("parked")}
          onError={soundIs("failed")}
        />
      )}
      <div className="sound-trim-fields">
        <label>
          From{" "}
          <input
            type="number"
            step={0.1}
            min={0}
            max={span}
            value={(trim[0] - w0).toFixed(1)}
            disabled={!include}
            onChange={(event) => set(w0 + Number(event.target.value), "start")}
          />{" "}
          s
        </label>
        <label>
          to{" "}
          <input
            type="number"
            step={0.1}
            min={0}
            max={span}
            value={(trim[1] - w0).toFixed(1)}
            disabled={!include}
            onChange={(event) => set(w0 + Number(event.target.value), "end")}
          />{" "}
          s
        </label>
        <span className="muted">
          {(trim[1] - trim[0]).toFixed(1)} s of at most {SOUND_MAX_S} s
        </span>
      </div>
      {include && onMode && onImprove && improve && (
        <SoundVersion
          mode={mode}
          improve={improve}
          onMode={onMode}
          onImprove={onImprove}
          voicesStart={voicesStart(sound, trim)}
        />
      )}
    </div>
  );
}
