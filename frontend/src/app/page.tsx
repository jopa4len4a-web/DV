'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { FunnelBar, Sparkline, StackedBars } from '@/components/charts';
import { IconAlert, IconCheck, IconChevronRight, IconRefresh } from '@/components/icons';
import { useLive } from '@/components/shell/LiveContext';
import {
  Badge,
  Metric,
  MetricGrid,
  Notice,
  Page,
  PageHeader,
  Panel,
  Spinner,
  Tone,
} from '@/components/ui/Primitives';
import { api } from '@/lib/api';
import { accountStatus } from '@/lib/labels';

type SeriesPoint = { hour: string; likes: number; skips: number; incoming: number };

const STEPS = [
  { key: 'acc', title: 'Аккаунт', href: '/accounts' },
  { key: 'tpl', title: 'Анкета', href: '/templates' },
  { key: 'filter', title: 'Фильтр', href: '/filters' },
  { key: 'worker', title: 'Запуск', href: '/accounts' },
];

function statusTone(status: string): Tone {
  if (status === 'active') return 'ok';
  if (status === 'shadow' || status === 'banned') return 'bad';
  if (status === 'paused' || status === 'connecting') return 'warn';
  return 'default';
}

function hours24(series: SeriesPoint[]): SeriesPoint[] {
  return Array.from({ length: 24 }, (_, i) => {
    const hour = `${String(i).padStart(2, '0')}:00`;
    return series.find((s) => s.hour.endsWith(hour)) ?? { hour, likes: 0, skips: 0, incoming: 0 };
  });
}

export default function HomePage() {
  const { stats, accounts, running, online } = useLive();
  const [series, setSeries] = useState<SeriesPoint[]>([]);
  const [counts, setCounts] = useState({ templates: 0, filters: 0 });
  const [loading, setLoading] = useState(true);

  const loadSlow = useCallback(async () => {
    const [ser, tpl, flt] = await Promise.all([
      api.swipeSeries().catch(() => [] as SeriesPoint[]),
      api.templates().catch(() => []),
      api.filters().catch(() => []),
    ]);
    setSeries(ser);
    setCounts({ templates: tpl.length, filters: flt.length });
    setLoading(false);
  }, []);

  useEffect(() => {
    loadSlow();
    const id = setInterval(loadSlow, 60000);
    return () => clearInterval(id);
  }, [loadSlow]);

  const day = hours24(series);
  const likes = day.map((s) => s.likes);
  const skips = day.map((s) => s.skips);
  const incoming = day.map((s) => s.incoming);
  const labels = day.map((s) => s.hour);
  const likes24 = likes.reduce((a, b) => a + b, 0);
  const skips24 = skips.reduce((a, b) => a + b, 0);
  const reviewed = likes24 + skips24;
  const risky = accounts.filter((a) => a.shadow_score >= 0.5);

  const done: Record<string, boolean> = {
    acc: accounts.length > 0,
    tpl: counts.templates > 0,
    filter: counts.filters > 0,
    worker: running,
  };

  return (
    <Page>
      <PageHeader
        title="Обзор"
        actions={
          <button type="button" className="cf-btn-secondary" onClick={loadSlow}>
            {loading ? <Spinner size={13} /> : <IconRefresh size={14} />}
            Обновить
          </button>
        }
      />

      {online === false && (
        <div className="mb-5">
          <Notice tone="bad">
            <IconAlert size={16} className="mt-px shrink-0" />
            Сервер недоступен
          </Notice>
        </div>
      )}

      {online && risky.length > 0 && (
        <div className="mb-5">
          <Notice tone="warn">
            <IconAlert size={16} className="mt-px shrink-0" />
            {risky.length} акк. с риском бана
          </Notice>
        </div>
      )}

      <MetricGrid cols={4}>
        <Metric
          label="Аккаунты"
          value={stats ? `${stats.accounts_active}/${stats.accounts_total}` : '—'}
          foot={risky.length ? `${risky.length} риск` : undefined}
        />
        <Metric label="Лайки" value={stats?.likes_sent_today ?? '—'}>
          <Sparkline data={likes} height={28} />
        </Metric>
        <Metric
          label="Входящие"
          value={stats?.likes_received_today ?? '—'}
          foot={`${stats?.mutual_today ?? 0} взаимных`}
        />
        <Metric
          label="Лиды"
          value={stats?.leads_total ?? '—'}
          foot={`${stats?.mutual_today ?? 0} взаимных`}
        />
      </MetricGrid>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <Panel title="Активность, 24 ч">
          <StackedBars
            labels={labels}
            series={[
              { label: 'Лайки', values: likes, color: 'var(--accent)' },
              { label: 'Пропуски', values: skips, color: 'var(--bg-active)' },
              { label: 'Входящие', values: incoming, color: 'var(--info)' },
            ]}
          />
        </Panel>

        <Panel title="Воронка">
          <FunnelBar
            steps={[
              { label: 'Просмотры', value: reviewed, color: 'var(--bg-active)' },
              { label: 'Лайки', value: likes24, color: 'var(--info)' },
              { label: 'Взаимные', value: stats?.mutual_today ?? 0, color: 'var(--accent)' },
              { label: 'Лиды', value: stats?.leads_total ?? 0, color: 'var(--ok)' },
            ]}
          />
        </Panel>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Panel title="Задачи" bodyClassName="p-0">
          <ul className="m-0 list-none p-0">
            {STEPS.map((s) => (
              <li key={s.key} className="border-b border-border-soft last:border-0">
                <Link
                  href={s.href}
                  className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-bg-rail"
                >
                  <span
                    className={`grid h-6 w-6 shrink-0 place-items-center rounded-full border ${
                      done[s.key] ? 'border-ok bg-ok-soft text-ok' : 'border-border text-fg-muted'
                    }`}
                  >
                    {done[s.key] ? <IconCheck size={12} /> : ''}
                  </span>
                  <span className={`flex-1 text-[14.5px] ${done[s.key] ? 'text-fg-muted' : ''}`}>
                    {s.title}
                  </span>
                  <IconChevronRight size={15} className="shrink-0 text-fg-muted" />
                </Link>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel
          title="Аккаунты"
          action={
            <Link href="/accounts" className="cf-btn-ghost cf-btn-sm">
              Все
            </Link>
          }
          bodyClassName="p-0"
        >
          {accounts.length === 0 ? (
            <p className="px-4 py-10 text-center text-[14px] text-fg-tertiary">Пусто</p>
          ) : (
            <ul className="m-0 list-none p-0">
              {accounts.slice(0, 6).map((a) => (
                <li
                  key={a.id}
                  className="flex items-center gap-3 border-b border-border-soft px-4 py-3 last:border-0"
                >
                  <div className="min-w-0 flex-1 truncate text-[14.5px] font-medium">{a.label}</div>
                  <span className="cf-num shrink-0 text-[13px] text-fg-tertiary">
                    {a.likes_sent_today}↑ {a.mutual_today}♥
                  </span>
                  <Badge tone={statusTone(a.status)}>{accountStatus(a.status)}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </Page>
  );
}
