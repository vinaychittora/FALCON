// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { drawObservationOverlays, observationOverlays } from "../api/overlays";
import type { LiveState } from "../types";
import { contentRect } from "./VideoPlayer";
import { useTaxonNames } from "./TaxonNames";

/** Matches the server's preview rate (preview_max_fps 5). */
const PREVIEW_INTERVAL_MS = 200;

export interface CameraProfile {
  saved: boolean;
  name: string;
  url: string;
  username: string;
  has_password: boolean;
  audio_enabled: boolean;
  updated_at: string | null;
}

export function canReuseCameraPassword(
  profile: CameraProfile | null,
  url: string,
  username: string,
  password: string,
): boolean {
  return (
    !!profile?.saved &&
    profile.has_password &&
    !password &&
    sameCamera(profile.url, url.trim()) &&
    profile.username === username
  );
}

/** Same scheme, host and port: only the path or query may differ. Mirrors the
 *  server's rule (storage/cameras.py same_camera) for keeping a saved password. */
export function sameCamera(saved: string, url: string): boolean {
  const parse = (value: string) => {
    const match = /^(rtsps?):\/\/(\[[^\]]+\]|[^/:?#]+)(?::(\d+))?/i.exec(value);
    if (!match) return null;
    const scheme = match[1].toLowerCase();
    return {
      scheme,
      host: match[2].toLowerCase(),
      port: Number(match[3] || (scheme === "rtsps" ? 322 : 554)),
    };
  };
  const a = parse(saved);
  const b = parse(url);
  return (
    !!a && !!b && a.scheme === b.scheme && a.host === b.host && a.port === b.port
  );
}

/** "0.200,0.180,0.840,0.820" (the session's metric) as an area, or null for none or
 *  the whole frame. */
export function detectionArea(value: unknown): [number, number, number, number] | null {
  if (typeof value !== "string") return null;
  const parts = value.split(",").map(Number);
  if (parts.length !== 4 || parts.some((v) => !Number.isFinite(v))) return null;
  const [x0, y0, x1, y1] = parts;
  if (!(0 <= x0 && x0 < x1 && x1 <= 1 && 0 <= y0 && y0 < y1 && y1 <= 1)) return null;
  if (x0 <= 0.001 && y0 <= 0.001 && x1 >= 0.999 && y1 >= 0.999) return null;
  return [x0, y0, x1, y1];
}

export function validateCameraUrl(value: string): string | null {
  try {
    const parsed = new URL(value);
    if (!["rtsp:", "rtsps:"].includes(parsed.protocol) || !parsed.hostname)
      return "Enter an RTSP camera address, beginning with rtsp://.";
    if (parsed.username || parsed.password)
      return "Put the camera username and password in the separate fields below.";
    return null;
  } catch {
    return "Enter a complete RTSP camera address.";
  }
}

export function evidenceRecordingIssue(metrics: LiveState["metrics"]): string {
  return (
    [
      metrics.evidence_error,
      metrics.evidence_capture_fault,
      metrics.evidence_recording_fault,
    ].find((value): value is string => typeof value === "string" && !!value) ||
    ""
  );
}

/** The detection area when Live should open on it: clearly smaller than the frame (under
 *  80 % of it, as the size rules in the backend), else null (the webcam's 3 % edges). */
export function liveCropArea(value: unknown): [number, number, number, number] | null {
  const area = detectionArea(value);
  if (!area) return null;
  const [x0, y0, x1, y1] = area;
  return (x1 - x0) * (y1 - y0) < 0.8 ? area : null;
}

/** The part of a preview JPEG inside the area, as a new JPEG (done in the browser, so
 *  the server, the recordings and the detector are untouched). */
async function cropPreview(blob: Blob, area: [number, number, number, number]): Promise<Blob> {
  const bitmap = await createImageBitmap(blob);
  const [x0, y0, x1, y1] = area;
  const sx = Math.round(x0 * bitmap.width),
    sy = Math.round(y0 * bitmap.height),
    sw = Math.round((x1 - x0) * bitmap.width),
    sh = Math.round((y1 - y0) * bitmap.height);
  const out = document.createElement("canvas");
  out.width = sw;
  out.height = sh;
  out.getContext("2d")!.drawImage(bitmap, sx, sy, sw, sh, 0, 0, sw, sh);
  bitmap.close();
  return await new Promise<Blob>((resolve, reject) =>
    out.toBlob((b) => (b ? resolve(b) : reject(new Error("crop"))), "image/jpeg", 0.92),
  );
}

export function LivePreview({
  state,
  show,
  showUnresolved = false,
  whole = true,
  onWaiting,
  children,
}: {
  state: LiveState;
  show: boolean;
  /** Told when fresh pictures stop (true) and come back (false): Live's stream dot. */
  onWaiting?: (waiting: boolean) => void;
  /** Also draw boxes that have no species and no group yet. */
  showUnresolved?: boolean;
  /** Show the whole picture; false opens on the detection area (when there is one). */
  whole?: boolean;
  /** Extra overlays on the picture (time and frame rate). */
  children?: ReactNode;
}) {
  const taxonNames = useTaxonNames();
  const image = useRef<HTMLImageElement>(null),
    canvas = useRef<HTMLCanvasElement>(null);
  const [loaded, setLoaded] = useState(0),
    [frame, setFrame] = useState<string | null>(null),
    [waiting, setWaiting] = useState(false);
  const active = ["connecting", "live", "reconnecting"].includes(state.status);
  const area = liveCropArea(state.metrics?.detection_area);
  const crop = !whole && area ? area : null;
  const cropKey = crop ? crop.join(",") : "";
  // Fetch the next preview once the current one has arrived, at most every
  // PREVIEW_INTERVAL_MS (the server renders about 5 previews a second). While no
  // fresh frame is available (the camera or sensor node is restarting), keep the
  // last picture on screen and keep asking once a second until frames return.
  useEffect(() => {
    if (!active) return;
    let stopped = false,
      timer: number | undefined,
      current: string | null = null;
    async function poll() {
      let delay = PREVIEW_INTERVAL_MS;
      try {
        const response = await fetch(`/api/live/preview.jpg?t=${Date.now()}`, {
          cache: "no-store",
        });
        if (!response.ok) throw new Error(String(response.status));
        const blob = await response.blob();
        const url = URL.createObjectURL(crop ? await cropPreview(blob, crop) : blob);
        if (stopped) {
          URL.revokeObjectURL(url);
          return;
        }
        if (current) URL.revokeObjectURL(current);
        current = url;
        setFrame(url);
        setWaiting(false);
      } catch {
        if (stopped) return;
        setWaiting(true);
        delay = 1000;
      }
      if (!stopped) timer = window.setTimeout(poll, delay);
    }
    poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      if (current) URL.revokeObjectURL(current);
      setFrame(null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- cropKey stands for crop
  }, [active, cropKey]);
  const reconnecting = active && (waiting || state.status === "reconnecting");
  useEffect(() => {
    onWaiting?.(waiting);
  }, [waiting, onWaiting]);
  // The player goes away: nothing is waiting any more.
  useEffect(() => () => onWaiting?.(false), [onWaiting]);
  useEffect(() => {
    const img = image.current,
      c = canvas.current;
    if (!img || !c) return;
    function draw() {
      if (!img || !c) return;
      const width = img.clientWidth,
        height = img.clientHeight,
        ratio = window.devicePixelRatio || 1;
      c.width = width * ratio;
      c.height = height * ratio;
      const ctx = c.getContext("2d")!;
      ctx.scale(ratio, ratio);
      if (!show || !img.naturalWidth) return;
      const rect = contentRect(
        width,
        height,
        img.naturalWidth,
        img.naturalHeight,
      );
      if (crop) {
        // The picture shown is the area: boxes (in shares of the whole frame) are drawn
        // through the whole frame's rectangle as it would lie around the area, and
        // clipped to the picture.
        const [cx0, cy0, cx1, cy1] = crop;
        const sx = rect.width / (cx1 - cx0),
          sy = rect.height / (cy1 - cy0);
        const whole = { x: rect.x - cx0 * sx, y: rect.y - cy0 * sy, width: sx, height: sy };
        ctx.save();
        ctx.beginPath();
        ctx.rect(rect.x, rect.y, rect.width, rect.height);
        ctx.clip();
        drawObservationOverlays(
          ctx,
          observationOverlays(state.visual, taxonNames, { showUnresolved }),
          whole,
          width,
        );
        ctx.restore();
        return;
      }
      // The detection area: the part of the picture the detector looks at, drawn as
      // a thin dashed outline so nothing FALCON ignores is hidden from view.
      const area = detectionArea(state.metrics?.detection_area);
      if (area) {
        const [x0, y0, x1, y1] = area;
        ctx.save();
        ctx.setLineDash([6, 4]);
        ctx.lineWidth = 1;
        ctx.strokeStyle = "rgba(255, 255, 255, 0.7)";
        ctx.strokeRect(
          rect.x + x0 * rect.width + 0.5,
          rect.y + y0 * rect.height + 0.5,
          (x1 - x0) * rect.width,
          (y1 - y0) * rect.height,
        );
        ctx.restore();
      }
      drawObservationOverlays(
        ctx,
        observationOverlays(state.visual, taxonNames, { showUnresolved }),
        rect,
        width,
      );
    }
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(img);
    return () => observer.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- cropKey stands for crop
  }, [state.visual, state.metrics?.detection_area, cropKey, show, showUnresolved, loaded, taxonNames]);
  return (
    <div className="player live-preview">
      <img
        ref={image}
        src={frame ?? undefined}
        hidden={!frame}
        alt={state.name ? `Live view from ${state.name}` : "Live camera view"}
        onLoad={() => setLoaded((n) => n + 1)}
      />
      <canvas ref={canvas} aria-hidden="true" />
      {/* A live picture speaks for itself; the label shows only when something is off. */}
      {(reconnecting || state.status !== "live") && (
        <span className="live-indicator">
          <i />
          {reconnecting ? "RECONNECTING" : state.status.toUpperCase()}
        </span>
      )}
      {reconnecting && (
        <span className="live-reconnecting" role="status">
          {frame
            ? "Waiting for the camera. Showing the last picture; it resumes by itself."
            : "Waiting for the camera picture…"}
        </span>
      )}
      {children}
    </div>
  );
}
