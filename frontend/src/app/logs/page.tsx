'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { IconHeart, IconList, IconRefresh, IconX } from '@/components/icons';
import {
  Badge,
  EmptyState,
  Page,
  PageHeader,
  Panel,
  Segmented,
  Spinner,
  Tabs,
  Tone,
} from '@/components/ui/Primitives';
import { api } from '@/lib/api';
import { logLevel, swipeAction } from '@/lib/labels';

type LogRow = {
  id: number;
  level: string;
  source: string;
  message: string;
  created_at: string;
};
type SwipeRow = {
  id: number;
  action: string;
  profile_name: string;
  score: number;
  reason: string;
};

type Tab = 'swipes' | 'system';
type Level = 'all' | 'info' | 'warning' | 'error';

function levelTone(level: string): Tone {
  if (level === 'error' || level === 'critical') return 'bad';
  if (level === 'warning' || level === 'warn') return 'warn';
  return 'default';
}

function time(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleTimeString('ru');
}

export default function LogsPage() {
  const [tab, setTab] = useState<Tab>('swipes');
  const [level, setLevel] = useState<Level>('all');
  const [logs, setLogs] = useState<LogRow[]>([]);
  const [swipes, setSwipes] = useState<SwipeRow[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const [l, s] = await Promise.all([
      api.logs().catch(() => [] as LogRow[]),
      api.swipes().catch(() => [] as SwipeRow[]),
    ]);
    setLogs(l);
    setSwipes(s);
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 10000);
    return () => clearInterval(id);
  }, [load]);

  const visibleLogs = useMemo(
    () => (level === 'all' ? logs : logs.filter((l) => l.level === level)),
    [logs, level],
  );

  const likeCount = swipes.filter((s) => s.action === 'like').length;

  return (
    <Page>
      <PageHeader
        title="Журнал"
        actions={
          <button type="button" className="cf-btn-secondary" onClick={load}>
            {loading ? <Spinner size={12} /> : <IconRefresh size={13} />}
            Обновить
          </button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Tabs<Tab>
          value={tab}
          onChange={setTab}
          options={[
            { id: 'swipes', label: 'Свайпы', count: swipes.length },
            { id: 'system', label: 'События', count: logs.length },
          ]}
        />
        {tab === 'system' && (
          <Segmented<Level>
            value={level}
            onChange={setLevel}
            options={[
              { id: 'all', label: 'Все' },
              { id: 'info', label: 'Инфо' },
              { id: 'warning', label: 'Внимание' },
              { id: 'error', label: 'Ошибка' },
            ]}
          />
        )}
      </div>

      {tab === 'swipes' ? (
        <Panel
          title={`Свайпы · ${swipes.length}`}
          action={
            <span className="text-[11.5px] text-fg-muted">
              {swipes.length ? `${likeCount} лайков из ${swipes.length}` : ''}
            </span>
          }
          bodyClassName="p-0"
        >
          {swipes.length === 0 ? (
            <EmptyState
              icon={<IconHeart size={17} />}
              title="Пусто"
            />
          ) : (
            <div className="cf-scroll overflow-x-auto">
              <table className="cf-table min-w-[620px]">
                <thead>
                  <tr>
                    <th className="w-20">Действие</th>
                    <th>Профиль</th>
                    <th className="w-24 text-right">Оценка</th>
                    <th>Причина</th>
                  </tr>
                </thead>
                <tbody>
                  {swipes.map((s) => (
                    <tr key={s.id}>
                      <td>
                        {s.action === 'like' ? (
                          <span className="flex items-center gap-1.5 text-accent">
                            <IconHeart size={13} /> {swipeAction(s.action)}
                          </span>
                        ) : (
                          <span className="flex items-center gap-1.5 text-fg-muted">
                            <IconX size={13} /> {swipeAction(s.action)}
                          </span>
                        )}
                      </td>
                      <td className="font-medium">{s.profile_name || '—'}</td>
                      <td className="cf-num text-right text-fg-secondary">
                        {s.score != null ? s.score.toFixed(2) : '—'}
                      </td>
                      <td className="text-fg-tertiary">{s.reason || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      ) : (
        <Panel title={`События · ${visibleLogs.length}`} bodyClassName="p-0">
          {visibleLogs.length === 0 ? (
            <EmptyState
              icon={<IconList size={17} />}
              title={logs.length ? 'Ничего нет' : 'Пусто'}
            />
          ) : (
            <ul className="m-0 list-none p-0">
              {visibleLogs.map((l) => (
                <li
                  key={l.id}
                  className="flex items-start gap-3 border-b border-border-soft px-4 py-2.5 last:border-0"
                >
                  <span className="cf-num w-14 shrink-0 pt-0.5 font-mono text-[11px] text-fg-muted">
                    {time(l.created_at)}
                  </span>
                  <Badge tone={levelTone(l.level)}>{logLevel(l.level)}</Badge>
                  <div className="min-w-0 flex-1">
                    <p className="break-words text-[14px]">{l.message}</p>
                    <p className="mt-0.5 font-mono text-[12px] text-fg-muted">{l.source}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}
    </Page>
  );
}
