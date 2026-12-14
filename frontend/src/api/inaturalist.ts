// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { api } from "./client";

/** iNaturalist posting: only the owner's Post press sends anything. */

export interface InatAccount {
  login: string;
  name: string | null;
  expires_at: string;
}

export interface PostableVisit {
  encounter_id: string;
  name: string | null;
  scientific_name: string | null;
  first_captured_at: string | null;
  duration_ms: number;
  records: number;
  review_status: string;
  thumbnail_event_id: string;
  node: string;
  /** "audio" for a sound visit (its tile is the spectrogram). */
  modality?: "visual" | "audio";
  /** The tile's own address, when it is not the detection thumbnail (the pinned link
   * visit shows its first suggested frame, as the panel does). */
  tile_url?: string;
}

export interface PostedVisit {
  encounter_id: string;
  observation_id: number;
  url: string;
  scientific_name: string | null;
  posted_at: string;
}

export interface VisitList {
  visits: PostableVisit[];
  posted: PostedVisit[];
  posted_today: number;
  daily_cap: number;
}

export interface PostPreview {
  encounter_id: string;
  node: string;
  species: { scientific_name: string | null; common_name: string | null };
  taxon: {
    id: number;
    name: string;
    common_name: string | null;
    rank: string;
  } | null;
  observed_at: string | null;
  duration_ms: number;
  frames: {
    event_id: string;
    captured_at: string | null;
    score: number | null;
    /** The box around the animal (where the crop tool starts); from FALCON 19 Nov on. */
    box?: number[];
  }[];
  /** Present when this FALCON posts whole frames and accepts crops (19 Nov on). */
  max_photos?: number;
  /** "sound": a visit only heard (calls), posted with its sound and no photos. */
  kind: "picture" | "sound";
  sound: VisitSound | null;
  description: string;
  location: "obscured" | null;
  tags: string;
  posted: PostedVisit | null;
  posted_today: number;
  daily_cap: number;
  problems: string[];
  warnings: string[];
}

export const keyStatus = () =>
  api<{ account: InatAccount | null }>("/inaturalist/key");
export const pasteKey = (key: string) =>
  api<{ account: InatAccount }>("/inaturalist/key", {
    method: "POST",
    body: JSON.stringify({ key }),
  });
export const forgetKey = () =>
  api<{ account: null }>("/inaturalist/key", { method: "DELETE" });

/** Sign in on the PC: whether it can be used here, and whether it is set up. */
export interface SignInStatus {
  here: boolean;
  application_id: "set" | "not set" | null;
  notice: string | null;
}
export const AUTHORIZE = "https://www.inaturalist.org/oauth/authorize?";
export const signInStatus = () => api<SignInStatus>("/inaturalist/signin");
export const saveApplicationId = (applicationId: string) =>
  api<{ application_id: "set" }>("/inaturalist/signin/app", {
    method: "PUT",
    body: JSON.stringify({ application_id: applicationId }),
  });
/** Start a sign-in; the answer is iNaturalist's authorize address, or null. */
export async function startSignIn(): Promise<string | null> {
  const response = await fetch("/oauth/start", {
    method: "POST",
    credentials: "same-origin",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ return_to: "/#/posting" }),
  });
  if (!response.ok) return null;
  const body = (await response.json().catch(() => null)) as { location?: unknown } | null;
  return typeof body?.location === "string" ? body.location : null;
}

export const getNote = () => api<{ note: string }>("/inaturalist/note");
export const saveNote = (note: string) =>
  api<{ note: string }>("/inaturalist/note", {
    method: "PUT",
    body: JSON.stringify({ note }),
  });

export interface Spot {
  latitude: number | null;
  longitude: number | null;
}
export const getSpot = (nodeId: string) =>
  api<Spot>(`/inaturalist/spots/${encodeURIComponent(nodeId)}`);
export const saveSpot = (nodeId: string, text: string) =>
  api<Spot>(`/inaturalist/spots/${encodeURIComponent(nodeId)}`, {
    method: "PUT",
    body: JSON.stringify({ text }),
  });

export const postableVisits = () => api<VisitList>("/inaturalist/visits");
/** With repost, a visit posted before previews as if it were not: asked only after
 * earlierPost said "gone". Post asks iNaturalist again itself before sending anything. */
export const postPreview = (encounterId: string, repost = false) =>
  api<PostPreview>(
    `/inaturalist/visits/${encodeURIComponent(encounterId)}/preview${repost ? "?repost=true" : ""}`,
  );
/** For a visit posted before: is the owner's observation still on iNaturalist? "there", "gone"
 * (the owner deleted it; the visit may be posted again) or "unknown" (could not be told). One
 * read of iNaturalist, asked only by the panel of that visit. */
export type EarlierState = "there" | "gone" | "unknown";
export const earlierPost = (encounterId: string) =>
  api<{ state: EarlierState }>(
    `/inaturalist/visits/${encodeURIComponent(encounterId)}/earlier`,
  );
/** The line for each answer about the earlier post (13 Dec 2026). */
export const EARLIER_LINE: Record<EarlierState | "asking", string> = {
  asking: "Looking at your earlier post on iNaturalist…",
  there: "Already posted. To post it again, delete your observation on iNaturalist first.",
  gone: "Your earlier post is no longer on iNaturalist. You can post this record again.",
  unknown: "FALCON could not look at your earlier post on iNaturalist.",
};
export type Crop = [number, number, number, number];
/** The owner's picture sliders for Improved (13 Dec 2026), 0 to 1: brightness, contrast and
 * highlights start in the middle (unchanged), noise at 0 (none). The server clamps them. */
export interface PictureLook {
  brightness: number;
  contrast: number;
  highlights: number;
  noise: number;
}
export const DEFAULT_LOOK: PictureLook = { brightness: 0.5, contrast: 0.5, highlights: 0.5, noise: 0 };
/** The values sent and asked for, rounded alike, so the post renders the picture the owner saw. */
export const sentLook = (look: PictureLook): PictureLook => ({
  brightness: Number(look.brightness.toFixed(2)),
  contrast: Number(look.contrast.toFixed(2)),
  highlights: Number(look.highlights.toFixed(2)),
  noise: Number(look.noise.toFixed(2)),
});
/** Every slider at its start: the pictures are today's, bit for bit. */
export const lookNeutral = (look: PictureLook) => {
  const sent = sentLook(look);
  return (Object.keys(DEFAULT_LOOK) as (keyof PictureLook)[]).every((key) => sent[key] === DEFAULT_LOOK[key]);
};
/** The sliders that change the pictures: Improved with at least one slider off its start. */
export const activeLook = (version: { mode: SoundMode; look: PictureLook }): PictureLook | null =>
  version.mode === "improved" && !lookNeutral(version.look) ? sentLook(version.look) : null;
/** A chosen frame as it would be posted: the whole frame, or the owner's crop of it, and
 * with `look` the owner's picture sliders (the same server function Post uses). */
/** A crop as sent and as asked for, rounded alike (four decimals), so the posted picture is
 * cut exactly as the reviewed one. */
export const sentCrop = (crop: Crop): Crop => crop.map((v) => Number(v.toFixed(4))) as Crop;
export const photoUrl = (encounterId: string, eventId: string, crop?: Crop | null, look?: PictureLook | null) => {
  const query = [
    crop ? `crop=${sentCrop(crop).map((v) => v.toFixed(4)).join(",")}` : "",
    look
      ? `improved=true&brightness=${look.brightness.toFixed(2)}&contrast=${look.contrast.toFixed(2)}` +
        `&highlights=${look.highlights.toFixed(2)}&noise=${look.noise.toFixed(2)}`
      : "",
  ].filter(Boolean).join("&");
  return `/api/inaturalist/visits/${encodeURIComponent(encounterId)}/photos/${encodeURIComponent(eventId)}.jpg${query ? `?${query}` : ""}`;
};
/** Original or Improved and the slider positions for one visit, in this browser only, next
 * to its crops; a new visit starts on Original with the sliders at their start. */
export function savedLook(encounterId: string): { mode: SoundMode; look: PictureLook } {
  try {
    const value = JSON.parse(localStorage.getItem(`falcon.posting.look.${encounterId}`) ?? "null") as {
      mode?: unknown;
      look?: Partial<Record<keyof PictureLook, unknown>>;
    } | null;
    const look = { ...DEFAULT_LOOK };
    for (const key of Object.keys(DEFAULT_LOOK) as (keyof PictureLook)[]) {
      const v = value?.look?.[key];
      if (typeof v === "number" && Number.isFinite(v)) look[key] = v;
    }
    return { mode: value?.mode === "improved" ? "improved" : "original", look };
  } catch {
    return { mode: "original", look: { ...DEFAULT_LOOK } };
  }
}
export function saveLook(encounterId: string, value: { mode: SoundMode; look: PictureLook } | null) {
  try {
    const key = `falcon.posting.look.${encounterId}`;
    if (value) localStorage.setItem(key, JSON.stringify(value));
    else localStorage.removeItem(key);
  } catch {
    /* storage may be unavailable */
  }
}
/** The visit's sound: seconds in its recording (stay video or sound record). */
export interface VisitSound {
  kind: "video" | "audio";
  evidence_id: string;
  window: [number, number];
  heard: { start: number; end: number; confidence: number }[];
  trim: [number, number];
  include: boolean;
  /** Speech the detector found (recording seconds), silenced in what is posted;
   * null when nothing could check this sound. */
  speech?: [number, number][] | null;
  /** Set when the sound is unchecked: what the owner should do. */
  note?: string | null;
  /** Saved before 11 Dec 2026: voices were silenced at home. */
  already_cut?: boolean;
}
export const SOUND_MAX_S = 60;

/** The owner's sliders for the improved sound (13 Dec 2026): loudness, noise and voices from 0
 * to 1, the pitch range in Hz, and the Voices switch. The server clamps every value. */
export interface SoundImprove {
  loudness: number;
  noise: number;
  low_hz: number;
  high_hz: number;
  voices: number;
  /** Voices turned down over the whole sound (on) or left as recorded (off). Never stored:
   * each record starts by its speech check (voicesStart). */
  voices_on: boolean;
}
export type SoundMode = "original" | "improved";
/** Where the sliders start: the Clean button's level and noise reduction, the low
 * rumble cut, the top open, voices about 18 dB down over the whole sound. */
export const DEFAULT_IMPROVE: SoundImprove = {
  loudness: 0.5,
  noise: 0.5,
  low_hz: 250,
  high_hz: 24000,
  voices: 0.5,
  voices_on: true,
};
/** How the Voices switch starts: on when speech was heard inside the chosen part (`trim`;
 * without one, anywhere in the sound) or nothing could check it; off (the bird left as
 * recorded) when none was found there. The same rule as the speech line, so they agree. */
export const voicesStart = (
  sound: Pick<VisitSound, "speech"> | null | undefined,
  trim?: [number, number] | null,
): boolean => {
  if (sound?.speech == null) return true;
  if (!trim) return sound.speech.length > 0;
  return sound.speech.some(([a, b]) => b > trim[0] && a < trim[1]);
};
/** The Voices switch of one record, latched as the page opens it (by the chosen part);
 * moving the trim afterwards never flips it; only the owner's tap or Reset sets it again. */
export type VoicesLatch = { id: string; on: boolean };
export const latchVoices = (
  latch: VoicesLatch | null,
  id: string,
  sound: Pick<VisitSound, "speech"> | null | undefined,
  trim: [number, number] | null | undefined,
): VoicesLatch => (latch?.id === id ? latch : { id, on: voicesStart(sound, trim) });
/** The stored slider positions (NOTE 221: version 2, when Voices' meaning changed). */
const SOUND_STORE_VERSION = 2;
type StoredImprove = Omit<SoundImprove, "voices_on">;
const STORED_KEYS: (keyof StoredImprove)[] = ["loudness", "noise", "low_hz", "high_hz", "voices"];
/** The pitch slider runs from 50 Hz to 16 kHz on a log scale; its top is "open". */
export const PITCH_MIN_HZ = 50;
export const PITCH_MAX_HZ = 16000;
export const PITCH_OPEN_HZ = 24000;
export const pitchToHz = (position: number) =>
  position >= 1 ? PITCH_OPEN_HZ : PITCH_MIN_HZ * (PITCH_MAX_HZ / PITCH_MIN_HZ) ** Math.max(0, position);
export const hzToPitch = (hz: number) =>
  hz >= PITCH_MAX_HZ ? 1 : Math.max(0, Math.log(hz / PITCH_MIN_HZ) / Math.log(PITCH_MAX_HZ / PITCH_MIN_HZ));

const SOUND_CHOICE_KEY = "falcon.posting.soundVersion";
/** The owner's last Original / Improved choice and slider positions, in this browser only. The
 * first time it is Original. */
export function savedSoundVersion(): { mode: SoundMode; improve: SoundImprove } {
  try {
    const value = JSON.parse(localStorage.getItem(SOUND_CHOICE_KEY) ?? "null") as {
      v?: unknown;
      mode?: unknown;
      improve?: Partial<Record<keyof StoredImprove, unknown>>;
    } | null;
    const improve = { ...DEFAULT_IMPROVE };
    for (const key of STORED_KEYS) {
      // A Voices position stored before version 2 meant something else: it starts once anew.
      if (key === "voices" && value?.v !== SOUND_STORE_VERSION) continue;
      const v = value?.improve?.[key];
      if (typeof v === "number" && Number.isFinite(v)) improve[key] = v;
    }
    return { mode: value?.mode === "improved" ? "improved" : "original", improve };
  } catch {
    return { mode: "original", improve: { ...DEFAULT_IMPROVE } };
  }
}
export function saveSoundVersion(mode: SoundMode, improve: SoundImprove) {
  try {
    const stored: Partial<StoredImprove> = {};
    for (const key of STORED_KEYS) stored[key] = improve[key];
    localStorage.setItem(SOUND_CHOICE_KEY, JSON.stringify({ v: SOUND_STORE_VERSION, mode, improve: stored }));
  } catch {
    /* storage may be unavailable */
  }
}

/** The line above the posted sound: unchecked, or what happens to the speech in the
 * trimmed part (stretches silenced in the original; in the improved sound voices turned
 * down over the whole recording, or posted as recorded with Voices off). The owner is always
 * asked to listen. */
export function speechLine(
  sound: VisitSound,
  trim: [number, number],
  mode: SoundMode = "original",
  voicesOn = true,
): string {
  if (sound.speech == null)
    return sound.note ?? "FALCON has not checked this sound for voices. Listen to it before you post.";
  const n = sound.speech.filter(([a, b]) => b > trim[0] && a < trim[1]).length;
  if (n === 0) return "FALCON found no speech in this sound. Listen before you post.";
  const stretches = `${n} ${n === 1 ? "stretch" : "stretches"}`;
  if (mode === "improved")
    return voicesOn
      ? `Speech heard in ${stretches}. Voices are turned down over the whole recording, not silenced. Listen before you post.`
      : `Speech heard in ${stretches} and posted as recorded. Listen before you post.`;
  return `FALCON silenced ${n} speech ${n === 1 ? "stretch" : "stretches"}. Listen before you post.`;
}
const improveQuery = (improve: SoundImprove | null | undefined) =>
  improve
    ? `improved=true&loudness=${improve.loudness.toFixed(2)}&noise=${improve.noise.toFixed(2)}` +
      `&low_hz=${Math.round(improve.low_hz)}&high_hz=${Math.round(improve.high_hz)}&voices=${improve.voices.toFixed(2)}` +
      `&voices_on=${improve.voices_on ? "true" : "false"}`
    : "";
/** The trimmed sound as Post would send it: the original, or improved with these sliders. */
export const soundUrl = (encounterId: string, start: number, end: number, improve?: SoundImprove | null) =>
  `/api/inaturalist/visits/${encodeURIComponent(encounterId)}/sound.wav?start=${start.toFixed(2)}&end=${end.toFixed(2)}` +
  (improve ? `&${improveQuery(improve)}` : "");
export const spectrogramUrl = (encounterId: string, improve?: SoundImprove | null) =>
  `/api/inaturalist/visits/${encodeURIComponent(encounterId)}/sound.png` +
  (improve ? `?${improveQuery(improve)}` : "");
/** A change of the switch or the sliders on top of the latest choice: nothing else in it
 * changes, so a slider move never undoes a later Original. */
export function changedVersion(
  current: { mode: SoundMode; improve: SoundImprove },
  change: { mode?: SoundMode; improve?: SoundImprove },
): { mode: SoundMode; improve: SoundImprove } {
  return { mode: change.mode ?? current.mode, improve: change.improve ?? current.improve };
}
/** What Post sends for the sound: nothing when it is not ticked, else the trim and, for
 * Improved, the sliders exactly as they show now. */
export function postedSound(
  offered: boolean,
  choice: { include: boolean; trim: [number, number] } | null,
  version: { mode: SoundMode; improve: SoundImprove },
): { start: number; end: number; improve?: SoundImprove } | null {
  if (!offered || !choice?.include) return null;
  const trim = { start: choice.trim[0], end: choice.trim[1] };
  return version.mode === "improved" ? { ...trim, improve: sentImprove(version.improve) } : trim;
}
/** The values sent: rounded the same way as in the preview URL, so the post renders the
 * very sound the owner heard. */
export const sentImprove = (improve: SoundImprove): SoundImprove => ({
  loudness: Number(improve.loudness.toFixed(2)),
  noise: Number(improve.noise.toFixed(2)),
  low_hz: Math.round(improve.low_hz),
  high_hz: Math.round(improve.high_hz),
  voices: Number(improve.voices.toFixed(2)),
  voices_on: improve.voices_on,
});

/** Keep a trim inside the window and at most SOUND_MAX_S long; `moved` says which end
 * the user moved, so the other one follows. */
export function clampTrim(
  [start, end]: [number, number],
  [w0, w1]: [number, number],
  moved: "start" | "end",
): [number, number] {
  let a = Math.max(w0, Math.min(start, w1 - 0.5));
  let b = Math.min(w1, Math.max(end, w0 + 0.5));
  if (b - a < 0.5) {
    if (moved === "start") b = Math.min(w1, a + 0.5);
    else a = Math.max(w0, b - 0.5);
  }
  if (b - a > SOUND_MAX_S) {
    if (moved === "start") b = a + SOUND_MAX_S;
    else a = b - SOUND_MAX_S;
  }
  return [Math.round(a * 100) / 100, Math.round(b * 100) / 100];
}

/** The sound choice for a visit (include + trim), kept in this browser until posted. */
export function savedTrim(
  encounterId: string,
): { include: boolean; trim: [number, number] } | null {
  try {
    const value = localStorage.getItem(`falcon.posting.sound.${encounterId}`);
    return value ? (JSON.parse(value) as { include: boolean; trim: [number, number] }) : null;
  } catch {
    return null;
  }
}
export function saveTrim(
  encounterId: string,
  value: { include: boolean; trim: [number, number] } | null,
) {
  try {
    const key = `falcon.posting.sound.${encounterId}`;
    if (value) localStorage.setItem(key, JSON.stringify(value));
    else localStorage.removeItem(key);
  } catch {
    /* storage may be unavailable */
  }
}

export const postVisit = (
  encounterId: string,
  frames: string[],
  sound: { start: number; end: number; improve?: SoundImprove } | null,
  description: string,
  crops: Record<string, Crop> = {},
  look: PictureLook | null = null,
) =>
  api<{ observation_id: number; url: string; problems: string[] }>(
    `/inaturalist/visits/${encodeURIComponent(encounterId)}/post`,
    {
      method: "POST",
      // Crops and picture sliders are sent only when there are any, so an older FALCON
      // keeps accepting posts.
      body: JSON.stringify({
        frames,
        sound,
        description,
        ...(Object.keys(crops).length ? { crops } : {}),
        ...(look ? { look } : {}),
      }),
    },
  );

export const MAX_PHOTOS = 3;

/** Where the crop tool starts: the box around the animal with room around it. */
export function suggestedCrop(box: number[] | null | undefined): Crop {
  if (!box || box.length !== 4) return [0.2, 0.2, 0.8, 0.8];
  const [x1, y1, x2, y2] = box;
  const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
  const w = Math.min(1, Math.max(0.25, (x2 - x1) * 2));
  const h = Math.min(1, Math.max(0.25, (y2 - y1) * 2));
  const left = Math.min(Math.max(0, cx - w / 2), 1 - w);
  const top = Math.min(Math.max(0, cy - h / 2), 1 - h);
  return [left, top, left + w, top + h];
}

/** Keep a crop inside the frame and at least `min` wide and high. */
export function clampCrop([x1, y1, x2, y2]: Crop, min = 0.08): Crop {
  const w = Math.min(1, Math.max(min, x2 - x1));
  const h = Math.min(1, Math.max(min, y2 - y1));
  const left = Math.min(Math.max(0, x1), 1 - w);
  const top = Math.min(Math.max(0, y1), 1 - h);
  return [left, top, left + w, top + h];
}

/** The owner's crops for a visit, kept in this browser until it is posted. */
export function savedCrops(encounterId: string): Record<string, Crop> {
  try {
    const value = localStorage.getItem(`falcon.posting.crops.${encounterId}`);
    const parsed = value ? (JSON.parse(value) as unknown) : null;
    return parsed && typeof parsed === "object" ? (parsed as Record<string, Crop>) : {};
  } catch {
    return {};
  }
}
export function saveCrops(encounterId: string, crops: Record<string, Crop> | null) {
  try {
    const key = `falcon.posting.crops.${encounterId}`;
    if (crops && Object.keys(crops).length) localStorage.setItem(key, JSON.stringify(crops));
    else localStorage.removeItem(key);
  } catch {
    /* storage may be unavailable */
  }
}

export interface VisitClip {
  evidence_id: string;
  start_s: number;
  end_s: number;
  detections: { event_id: string; t: number }[];
  filmstrip: number[];
  /** Where a frame may be picked, in seconds of the recording; present when FALCON
   * allows frames outside the visit's own part (from 19 Nov, after a restart). */
  pick_range?: [number, number];
  /** Pictures per second of the recording; absent from older servers. */
  fps?: number | null;
}

/** One picture of the recording, in seconds: 1/20 s for stays, 1/15 s when unknown. */
export function frameStep(clip: Pick<VisitClip, "fps">): number {
  return clip.fps && clip.fps >= 1 ? 1 / clip.fps : 1 / 15;
}

/** "a Red-vented Bulbul", "an Oriental Magpie-Robin". */
export const withArticle = (name: string) => `${/^[aeiou]/i.test(name) ? "an" : "a"} ${name}`;

/** Whether a moment may be picked: inside the visit, or anywhere in the recording when
 * FALCON allows that. */
export function pickable(clip: VisitClip, seconds: number): { inside: boolean; allowed: boolean } {
  const inside = seconds >= clip.start_s - 0.01 && seconds <= clip.end_s + 0.01;
  const range = clip.pick_range;
  const allowed = inside || (!!range && seconds >= range[0] - 0.01 && seconds <= range[1] + 0.01);
  return { inside, allowed };
}
export const visitClip = (encounterId: string) =>
  api<VisitClip>(`/inaturalist/visits/${encodeURIComponent(encounterId)}/clip`);
export const filmstripUrl = (encounterId: string) =>
  `/api/inaturalist/visits/${encodeURIComponent(encounterId)}/filmstrip.jpg`;
/** A frame picked from the recording, by its time in the recording. */
export const pickedId = (seconds: number) => `t:${seconds.toFixed(3)}`;

/** The photos chosen for a visit, kept in this browser until it is posted. */
export function savedPhotos(encounterId: string): string[] | null {
  try {
    const value = localStorage.getItem(`falcon.posting.photos.${encounterId}`);
    const list = value ? (JSON.parse(value) as unknown) : null;
    return Array.isArray(list) ? list.filter((id) => typeof id === "string") : null;
  } catch {
    return null;
  }
}
export function savePhotos(encounterId: string, ids: string[] | null) {
  try {
    const key = `falcon.posting.photos.${encounterId}`;
    if (ids) localStorage.setItem(key, JSON.stringify(ids));
    else localStorage.removeItem(key);
  } catch {
    /* storage may be unavailable; the choice then lasts until the page closes */
  }
}

/** "25.12, 75.81" or "25.12 75.81" -> [lat, lon], else null. */
export function parseSpot(text: string): [number, number] | null {
  const match = text
    .trim()
    .match(/^(-?\d{1,2}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)$/);
  if (!match) return null;
  const lat = Number(match[1]);
  const lon = Number(match[2]);
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lat, lon] : null;
}

/** "valid until 14:05 (5 h 12 min left)" */
export function keyExpiry(expiresAt: string, now = new Date()): string {
  const end = new Date(expiresAt);
  const minutes = Math.max(0, Math.round((end.getTime() - now.getTime()) / 60000));
  const left =
    minutes >= 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes} min`;
  const time = end.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return `valid until ${time} (${left} left)`;
}

/** The visit is the encounter id in the hash: "#/posting?visit=..." */
export function visitFromHash(hash: string): string | null {
  const query = hash.split("?")[1];
  return query ? new URLSearchParams(query).get("visit") : null;
}
