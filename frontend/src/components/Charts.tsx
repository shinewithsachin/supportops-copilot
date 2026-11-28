import { useState } from "react";
import { Link } from "react-router";
import { formatCount } from "../lib/format";

interface StatTileProps {
  label: string;
  value: string;
  note?: string;
  /** In-app page with the records behind the number, e.g. "/inbox?filter=escalated". */
  to?: string;
  /** External page, opened in a new tab. */
  href?: string;
}

export function StatTile({ label, value, note, to, href }: StatTileProps) {
  const body = (
    <>
      <div className="stat-label">
        {label}
        {(to || href) && (
          <span className="stat-go" aria-hidden="true">
            {href ? "↗" : "→"}
          </span>
        )}
      </div>
      <div className="stat-value">{value}</div>
      {note && <div className="stat-note">{note}</div>}
    </>
  );
  if (to) {
    return (
      <Link to={to} className="card stat-link">
        {body}
      </Link>
    );
  }
  if (href) {
    return (
      <a href={href} target="_blank" rel="noreferrer" className="card stat-link">
        {body}
      </a>
    );
  }
  return <div className="card">{body}</div>;
}

interface DailyPoint {
  day: string;
  value: number;
}

const W = 640;
const H = 200;
const PAD = { top: 18, right: 8, bottom: 26, left: 34 };

function niceMax(max: number): number {
  if (max <= 4) return 4;
  const pow = 10 ** Math.floor(Math.log10(max));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => max / s <= 4) ?? pow * 10;
  return Math.ceil(max / step) * step;
}

/** Single-series column chart: one hue, 24px max columns, 4px rounded caps, hover tooltip,
 *  latest value labelled, and a table view. */
export function DailyColumns({ data, label }: { data: DailyPoint[]; label: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const max = niceMax(Math.max(0, ...data.map((d) => d.value)));
  const ticks = [0, max / 2, max];
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const band = data.length ? innerW / data.length : innerW;
  const barW = Math.min(24, band * 0.6);
  const y = (v: number) => PAD.top + innerH - (v / max) * innerH;
  const dayLabel = (iso: string) =>
    new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

  return (
    <div>
      <div className="card-head">
        <h2>{label}</h2>
        <button className="btn btn-sm" onClick={() => setAsTable((v) => !v)}>
          {asTable ? "Show chart" : "Show table"}
        </button>
      </div>
      {data.length === 0 ? (
        <div className="empty small">No messages in this period yet.</div>
      ) : asTable ? (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Day</th>
                <th style={{ textAlign: "right" }}>{label}</th>
              </tr>
            </thead>
            <tbody>
              {data.map((d) => (
                <tr key={d.day}>
                  <td>{dayLabel(d.day)}</td>
                  <td style={{ textAlign: "right" }}>{formatCount(d.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="chart">
          <svg className="chart-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
            {ticks.map((t) => (
              <g key={t}>
                <line
                  x1={PAD.left}
                  x2={W - PAD.right}
                  y1={y(t)}
                  y2={y(t)}
                  stroke={t === 0 ? "var(--axis)" : "var(--grid)"}
                  strokeWidth={1}
                />
                <text x={PAD.left - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--text-2)">
                  {formatCount(t)}
                </text>
              </g>
            ))}
            {data.map((d, i) => {
              const cx = PAD.left + band * i + band / 2;
              const top = y(d.value);
              const h = Math.max(0, PAD.top + innerH - top);
              const r = Math.min(4, h);
              const x0 = cx - barW / 2;
              const path =
                h <= 0
                  ? ""
                  : `M${x0},${PAD.top + innerH} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + barW - r} Q${x0 + barW},${top} ${x0 + barW},${top + r} V${PAD.top + innerH} Z`;
              const isLast = i === data.length - 1;
              return (
                <g key={d.day}>
                  {path && <path d={path} fill="var(--series-1)" opacity={hover === null || hover === i ? 1 : 0.55} />}
                  {isLast && d.value > 0 && (
                    <text x={cx} y={top - 6} textAnchor="middle" fontSize="11" fill="var(--text)">
                      {formatCount(d.value)}
                    </text>
                  )}
                  {(data.length <= 10 || i % Math.ceil(data.length / 8) === 0 || isLast) && (
                    <text x={cx} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--text-2)">
                      {dayLabel(d.day)}
                    </text>
                  )}
                  <rect
                    x={PAD.left + band * i}
                    y={PAD.top}
                    width={band}
                    height={innerH}
                    fill="transparent"
                    onMouseEnter={() => setHover(i)}
                    onMouseLeave={() => setHover(null)}
                  />
                </g>
              );
            })}
          </svg>
          {hover !== null && data[hover] && (
            <div
              className="chart-tooltip"
              style={{
                left: `${((PAD.left + band * hover + band / 2) / W) * 100}%`,
                top: `${(y(data[hover].value) / H) * 100}%`,
              }}
            >
              <strong>{dayLabel(data[hover].day)}</strong>: {formatCount(data[hover].value)}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Horizontal bars for a single magnitude series, value at the bar tip. */
export function HBarList({ rows }: { rows: { label: string; value: number }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (rows.length === 0) return <div className="empty small">No tool calls yet.</div>;
  return (
    <div>
      {rows.map((r) => (
        <div className="hbar-row" key={r.label} title={`${r.label}: ${r.value}`}>
          <span className="muted">{r.label}</span>
          <div className="hbar-track">
            <div className="hbar-fill" style={{ width: `${(r.value / max) * 100}%` }} />
          </div>
          <span className="hbar-value">{formatCount(r.value)}</span>
        </div>
      ))}
    </div>
  );
}
