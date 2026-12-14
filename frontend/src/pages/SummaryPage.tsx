// Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, version 3 of
// the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  fetchSessions,
  fetchSummary,
  groupLabel,
  REVIEW_POLICIES,
  type ReviewPolicy,
  type SessionRow,
  type Summary,
} from "../api/summary";
import {
  rangeParams,
  readSummaryAddress,
  SUMMARY_DEFAULTS,
  summaryHash,
  summaryLink,
  type Period,
  type SummaryAddress,
} from "../api/address";
import {
  formatDateTime,
  formatDuration,
  fromLocalInput,
  toLocalInput,
} from "../api/format";
import Icon from "../components/Icon";
import { usePoll } from "../hooks/usePoll";
import Pill from "../ui/Pill";

const PERIODS: [Period, string][] = [
  ["24h", "Last 24 hours"],
  ["7d", "Last 7 days"],
  ["30d", "Last 30 days"],
  ["all", "All time"],
  ["custom", "Custom…"],
];

export function periodBounds(
  period: Period,
  from: string,
  to: string,
  now = new Date(),
) {
  if (period === "custom")
    return {
      captured_from: fromLocalInput(from),
      captured_to: fromLocalInput(to),
    };
  if (period === "all") return { captured_from: null, captured_to: null };
  const hours = { "24h": 24, "7d": 168, "30d": 720 }[period];
  return {
    captured_from: new Date(now.getTime() - hours * 3600_000).toISOString(),
    captured_to: null,
  };
}

function Tile({
  label,
  value,
  detail,
}: {
  label: string;
  value: ReactNode;
  detail?: string;
}) {
  return (
    <div className="summary-tile">
      <span>{label}</span>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </div>
  );
}

/**
 * A number that opens the Review list behind it (12 Dec 2026): same time, Count and
 * session, nothing hidden. Plain text when Review cannot list exactly these visits.
 */
export function CountLink({
  value,
  href,
  label,
}: {
  value: number;
  href: string | null;
  label: string;
}) {
  const text = value.toLocaleString();
  if (!href || value === 0) return <>{text}</>;
  return (
    <a className="count-link" href={href} aria-label={`${text} ${label}: open in Review`}>
      {text}
    </a>
  );
}

export function sessionState(row: SessionRow): {
  label: string;
  tone: "live" | "neutral" | "good" | "bad" | "muted";
} {
  if (row.active) return { label: "Observing now", tone: "live" };
  if (row.status === "failed")
    return { label: "Stopped with an error", tone: "bad" };
  if (!row.ended_at) return { label: "No end recorded", tone: "muted" };
  return { label: "Finished", tone: "neutral" };
}

export function SummaryView({
  summary,
  sessions,
  onNavigate,
  address = SUMMARY_DEFAULTS,
}: {
  summary: Summary | null;
  sessions: SessionRow[] | null;
  onNavigate: (page: string) => void;
  /** The Summary's own filters, carried by each number's link to Review. */
  address?: SummaryAddress;
}) {
  const totals = summary?.totals;
  const link = (extra: Parameters<typeof summaryLink>[1]) => summaryLink(address, extra);
  return (
    <>
      {summary && totals ? (
        <>
          <section className="summary-tiles" aria-label="Totals">
            <Tile
              label="Animal visits"
              value={<CountLink value={totals.visits} href={link({})} label="animal visits" />}
              detail={`${totals.records.toLocaleString()} analyzed frames and sound windows`}
            />
            <Tile
              label="Species"
              value={summary.species_count}
              detail={`${totals.identified.toLocaleString()} visits with a species name`}
            />
            <Tile
              label="Video / sound"
              value={
                <>
                  <CountLink value={totals.visual} href={link({ modality: "visual" })} label="video visits" />
                  {" / "}
                  <CountLink value={totals.audio} href={link({ modality: "audio" })} label="sound visits" />
                </>
              }
              detail="visits seen by the camera / heard by the microphone"
            />
            <Tile
              label="Reviewed"
              value={totals.reviewed.toLocaleString()}
              detail={`${totals.machine.toLocaleString()} still unreviewed model suggestions`}
            />
            <Tile
              label="Species unclear"
              value={totals.unresolved.toLocaleString()}
              detail={
                summary.groups.length
                  ? summary.groups
                      .map((item) => `${item.visits} ${groupLabel(item.group)}`)
                      .join(" · ")
                  : "none"
              }
            />
          </section>
          <section className="card summary-species" aria-label="Species">
            <div className="card-header">
              <div>
                <h2>Visits per species</h2>
                <p className="muted">{summary.note}</p>
              </div>
            </div>
            {summary.species.length ? (
              <div className="table-wrap">
                <table className="summary-table">
                  <thead>
                    <tr>
                      <th>Species</th>
                      <th className="num">Visits</th>
                      <th className="num">Reviewed</th>
                      <th className="num">Video</th>
                      <th className="num">Sound</th>
                      <th>First seen</th>
                      <th>Last seen</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.species.map((item) => (
                      <tr key={item.scientific_name}>
                        <td>
                          <strong>
                            {item.common_name ?? item.scientific_name}
                          </strong>
                          {item.common_name && <em>{item.scientific_name}</em>}
                        </td>
                        <td className="num">
                          <CountLink
                            value={item.visits}
                            href={link({ species: item.scientific_name })}
                            label={`visits of ${item.common_name ?? item.scientific_name}`}
                          />
                        </td>
                        <td className="num">
                          {item.reviewed.toLocaleString()}
                          {item.machine ? (
                            <small>
                              {" "}
                              + {item.machine.toLocaleString()} model
                            </small>
                          ) : null}
                        </td>
                        <td className="num">
                          <CountLink
                            value={item.visual}
                            href={link({ species: item.scientific_name, modality: "visual" })}
                            label={`video visits of ${item.common_name ?? item.scientific_name}`}
                          />
                        </td>
                        <td className="num">
                          <CountLink
                            value={item.audio}
                            href={link({ species: item.scientific_name, modality: "audio" })}
                            label={`sound visits of ${item.common_name ?? item.scientific_name}`}
                          />
                        </td>
                        <td>{formatDateTime(item.first_seen, false)}</td>
                        <td>{formatDateTime(item.last_seen, false)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">No species in this period yet.</p>
            )}
          </section>
        </>
      ) : (
        <p className="muted">Counting…</p>
      )}
      <section
        className="card summary-sessions"
        aria-label="Observation sessions"
      >
        <div className="card-header">
          <div>
            <h2>Observation sessions</h2>
            <p className="muted">
              One row each time a sensor or camera was started and stopped.
              Export a session on its own, or everything from the Export page.
            </p>
          </div>
          <a
            className="button"
            href="/api/evidence/export?scope=live"
            download
            title="Every field record with its review history, for backup. Its sound is complete, voices included: for your own keeping, not for sharing."
          >
            <Icon name="download" size={15} /> Complete archive
          </a>
        </div>
        {sessions ? (
          sessions.length ? (
            <div className="table-wrap">
              <table className="summary-table sessions-table">
                <thead>
                  <tr>
                    <th>Source</th>
                    <th>Started</th>
                    <th>Stopped</th>
                    <th className="num">Duration</th>
                    <th className="num">Visits</th>
                    <th>Species</th>
                    <th className="num">Clips</th>
                    <th>Export</th>
                  </tr>
                </thead>
                <tbody>
                  {sessions.map((row) => {
                    const state = sessionState(row);
                    return (
                      <tr
                        key={row.session_id}
                        className={row.active ? "active" : ""}
                      >
                        <td>
                          <strong>{row.name}</strong>
                          <Pill tone={state.tone}>{state.label}</Pill>
                          {row.clock_synchronized === false && (
                            <small className="warn">
                              Clock was not synchronized
                            </small>
                          )}
                        </td>
                        <td>{formatDateTime(row.started_at, false)}</td>
                        <td>
                          {row.ended_at
                            ? formatDateTime(row.ended_at, false)
                            : "—"}
                        </td>
                        <td className="num">
                          {row.duration_ms === null
                            ? "—"
                            : formatDuration(row.duration_ms)}
                        </td>
                        <td className="num">
                          {row.visits.toLocaleString()}
                          {row.unresolved ? (
                            <small>{row.unresolved} unclear</small>
                          ) : null}
                        </td>
                        <td>
                          {row.species_count ? (
                            <>
                              <strong>{row.species_count}</strong>
                              <small>
                                {row.species
                                  .slice(0, 3)
                                  .map(
                                    (item) =>
                                      item.common_name ?? item.scientific_name,
                                  )
                                  .join(", ")}
                                {row.species_count > 3 ? ", …" : ""}
                              </small>
                            </>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="num">{row.clips.toLocaleString()}</td>
                        <td className="actions">
                          <button
                            className="text-button"
                            onClick={() =>
                              onNavigate(`review?source=${row.source_id}`)
                            }
                          >
                            Review
                          </button>
                          <button
                            className="text-button"
                            onClick={() =>
                              onNavigate(`export?source=${row.source_id}`)
                            }
                          >
                            Camtrap DP
                          </button>
                          <a
                            className="text-button"
                            href={`/api/evidence/export?scope=live&source_id=${row.source_id}`}
                            download
                          >
                            Archive
                          </a>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted">No sessions recorded in this period.</p>
          )
        ) : (
          <p className="muted">Loading sessions…</p>
        )}
      </section>
    </>
  );
}

export default function SummaryPage({
  onNavigate,
}: {
  onNavigate: (page: string) => void;
}) {
  // Time, Count and Session live in the address too (12 Dec 2026), so Back from a Review
  // list opened here returns to the same counts.
  const [initial] = useState(() =>
    readSummaryAddress(typeof window === "undefined" ? "" : window.location.hash),
  );
  const [period, setPeriod] = useState<Period>(initial.period);
  const [from, setFrom] = useState(
    () => initial.from || toLocalInput(new Date(Date.now() - 7 * 86400_000)),
  );
  const [to, setTo] = useState(() => initial.to || toLocalInput(new Date()));
  const [review, setReview] = useState<ReviewPolicy>(initial.review);
  const [source, setSource] = useState(initial.source);
  const address: SummaryAddress = { period, from, to, review, source };
  const hash = summaryHash(address);
  const hashNow = useRef(hash);
  const typing = useRef(false);
  useEffect(() => {
    hashNow.current = hash;
    if (typeof window === "undefined" || !/^#\/?summary(\?|$)/.test(window.location.hash)) return;
    if (window.location.hash === hash) return;
    if (typing.current) window.history.replaceState(null, "", hash);
    else window.location.hash = hash;
    typing.current = false;
  }, [hash]);
  useEffect(() => {
    const onHash = () => {
      const now = window.location.hash;
      if (!/^#\/?summary(\?|$)/.test(now) || now === hashNow.current) return;
      const next = readSummaryAddress(now);
      setPeriod(next.period);
      if (next.from) setFrom(next.from);
      if (next.to) setTo(next.to);
      setReview(next.review);
      setSource(next.source);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  // The key holds the choices only. The bounds are worked out at each request, so a
  // rolling period still moves with the clock, but a re-render never starts a new request.
  const key = JSON.stringify({ period, from, to, review, source });
  const summary = usePoll(
    () =>
      fetchSummary({
        // A rolling period goes by name: Review lists opened from here share its count.
        ...rangeParams(period, periodBounds(period, from, to)),
        review,
        source_id: source || undefined,
      }),
    30000,
    key,
  );
  const sessions = usePoll(
    () => fetchSessions(periodBounds(period, from, to)),
    30000,
    key,
  );
  const sessionRows = useMemo(
    () => sessions.data?.sessions ?? null,
    [sessions.data],
  );
  const rows = useMemo(
    () =>
      sessionRows?.filter((row) => !source || row.source_id === source) ?? null,
    [sessionRows, source],
  );
  return (
    <div className="page summary-page">
      <header className="page-header">
        <div>
          <p>
            How many visits and species were recorded, in a period or per
            observation session. Export any session or the whole archive.
          </p>
        </div>
      </header>
      <section className="card filter-bar" aria-label="Filters">
        <div className="filter">
          <label htmlFor="summary-window">Time</label>
          <select
            id="summary-window"
            value={period}
            onChange={(change) => setPeriod(change.target.value as Period)}
          >
            {PERIODS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        {period === "custom" && (
          <>
            <div className="filter">
              <label htmlFor="summary-from">From</label>
              <input
                id="summary-from"
                type="datetime-local"
                value={from}
                onChange={(change) => {
                  typing.current = true;
                  setFrom(change.target.value);
                }}
              />
            </div>
            <div className="filter">
              <label htmlFor="summary-to">To</label>
              <input
                id="summary-to"
                type="datetime-local"
                value={to}
                onChange={(change) => {
                  typing.current = true;
                  setTo(change.target.value);
                }}
              />
            </div>
          </>
        )}
        <div className="filter">
          <label htmlFor="summary-review">Count</label>
          <select
            id="summary-review"
            value={review}
            onChange={(change) =>
              setReview(change.target.value as ReviewPolicy)
            }
            title={
              REVIEW_POLICIES.find((item) => item.value === review)?.detail
            }
          >
            {REVIEW_POLICIES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </div>
        <div className="filter grow">
          <label htmlFor="summary-source">Session</label>
          <select
            id="summary-source"
            value={source}
            onChange={(change) => setSource(change.target.value)}
          >
            <option value="">All sessions</option>
            {(sessionRows ?? []).map((row) => (
              <option key={row.session_id} value={row.source_id}>
                {row.name} · {formatDateTime(row.started_at, false)}
                {row.active ? " · observing now" : ""}
              </option>
            ))}
          </select>
        </div>
        <button
          className="icon-button"
          onClick={() => {
            summary.refresh();
            sessions.refresh();
          }}
          aria-label="Refresh"
        >
          <Icon name="refresh" size={17} />
        </button>
      </section>
      {(summary.error || sessions.error) && (
        <p className="banner banner-bad" role="alert">
          {summary.error || sessions.error}
        </p>
      )}
      <SummaryView
        summary={summary.data}
        sessions={rows}
        onNavigate={onNavigate}
        address={address}
      />
    </div>
  );
}
