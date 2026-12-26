'use client';

import { useState } from 'react';

export function Sparkline({
  data,
  color = 'var(--accent)',
  height = 30,
}: {
  data: number[];
  color?: string;
  height?: number;
}) {
  if (data.length < 2) return <div style={{ height }} />;
  const max = Math.max(...data, 1);
  const w = 100;
  const h = height;
  const pad = 2;
  const pt = (v: number, i: number) => {
    const x = (i / (data.length - 1)) * w;
    const y = h - pad - (v / max) * (h - pad * 2);
    return [x, y] as const;
  };
  const line = data.map((v, i) => pt(v, i).join(',')).join(' ');
  const area = `0,${h} ${line} ${w},${h}`;
  const id = `spark-${color.replace(/[^a-z0-9]/gi, '')}`;

  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      preserveAspectRatio="none"
      className="block w-full"
      style={{ height }}
    >
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.22" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={area} fill={`url(#${id})`} />
      <polyline
        points={line}
        fill="none"
        stroke={color}
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

type Series = { label: string; values: number[]; color: string };

export function StackedBars({
  labels,
  series,
  height = 132,
}: {
  labels: string[];
  series: Series[];
  height?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const len = labels.length;
  if (!len) return null;

  const totals = Array.from({ length: len }, (_, i) =>
    series.reduce((sum, s) => sum + (s.values[i] || 0), 0),
  );
  const max = Math.max(...totals, 1);
  const step = Math.max(1, Math.ceil(len / 8));

  return (
    <div>
      <div className="flex items-center gap-4 pb-3">
        {series.map((s) => (
          <span key={s.label} className="flex items-center gap-1.5 text-[13px] text-fg-tertiary">
            <span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />
            {s.label}
          </span>
        ))}
        <span className="ml-auto text-[13px] text-fg-muted">
          {hover != null ? `${labels[hover]} · ${totals[hover]}` : `макс ${max}`}
        </span>
      </div>

      <div className="relative" style={{ height }}>
        <div className="absolute inset-0 flex flex-col justify-between">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-px w-full bg-border-soft" />
          ))}
        </div>
        <div className="relative flex h-full items-end gap-[3px]">
          {labels.map((label, i) => (
            <div
              key={`${label}-${i}`}
              className="group flex h-full flex-1 cursor-default flex-col justify-end gap-px"
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              title={`${label}: ${series.map((s) => `${s.label} ${s.values[i] || 0}`).join(', ')}`}
            >
              {series.map((s) => {
                const v = s.values[i] || 0;
                if (!v) return null;
                return (
                  <div
                    key={s.label}
                    className="w-full rounded-[2px] transition-opacity"
                    style={{
                      height: `${(v / max) * 100}%`,
                      minHeight: 2,
                      background: s.color,
                      opacity: hover == null || hover === i ? 1 : 0.35,
                    }}
                  />
                );
              })}
              {!totals[i] && <div className="h-px w-full bg-border" />}
            </div>
          ))}
        </div>
      </div>

      <div className="mt-2 flex gap-[3px]">
        {labels.map((label, i) => (
          <div key={`${label}-x-${i}`} className="flex-1 text-center text-[10px] text-fg-muted">
            {i % step === 0 ? label : ''}
          </div>
        ))}
      </div>
    </div>
  );
}

export function FunnelBar({
  steps,
}: {
  steps: { label: string; value: number; color?: string }[];
}) {
  const max = Math.max(...steps.map((s) => s.value), 1);
  return (
    <div className="space-y-3">
      {steps.map((s, i) => {
        const prev = i > 0 ? steps[i - 1].value : null;
        const conv = prev && prev > 0 ? Math.round((s.value / prev) * 100) : null;
        return (
          <div key={s.label}>
            <div className="mb-1.5 flex items-baseline justify-between gap-3">
              <span className="text-[14px] text-fg-secondary">{s.label}</span>
              <span className="flex items-baseline gap-2">
                {conv != null && <span className="text-[11px] text-fg-muted">{conv}%</span>}
                <span className="cf-num text-[13px] font-semibold">{s.value}</span>
              </span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-sm bg-bg-active">
              <div
                className="h-full rounded-sm transition-all duration-500"
                style={{
                  width: `${Math.max((s.value / max) * 100, s.value ? 2 : 0)}%`,
                  background: s.color ?? 'var(--accent)',
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
