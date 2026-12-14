// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { useEffect, useState } from "react";
import { api } from "../api/client";

interface Retention {
  used_bytes: number;
  per_day_bytes: number;
  kept_for_good: number;
  keep_days: number;
  first_thinning: string | null;
}

const gb = (bytes: number) => `${(bytes / 1e9).toFixed(bytes < 10e9 ? 1 : 0)} GB`;

/** Two lines under System: what recordings use, then how they are kept. */
export function recordingsLines(r: Retention): [string, string] {
  return [
    `Recordings use ${gb(r.used_bytes)}, about ${gb(r.per_day_bytes)} a day · ` +
      `${r.kept_for_good} kept for good (confirmed or corrected)`,
    `Discarded: deleted the next night · Not reviewed: deleted after 7 days · ` +
      `Unsure: record kept, recording deleted after ${r.keep_days} days · ` +
      `Uncertain sound: not saved · Night pictures below 0.50: not saved`,
  ];
}

export default function RecordingsLine() {
  const [value, setValue] = useState<Retention | null>(null);
  useEffect(() => {
    api<Retention>("/evidence/retention")
      .then(setValue)
      .catch(() => setValue(null));
  }, []);
  if (!value) return null;
  const [use, rules] = recordingsLines(value);
  return (
    <>
      <p className="live-system-caption">{use}</p>
      <p className="live-system-caption">{rules}</p>
    </>
  );
}
