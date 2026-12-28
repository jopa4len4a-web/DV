'use client';

import { useCallback, useEffect, useState } from 'react';
import { AccountSheet } from '@/app/accounts/AccountSheet';
import { AddAccountWizard } from '@/app/accounts/AddAccountWizard';
import {
  IconDevice,
  IconHeart,
  IconPause,
  IconPlay,
  IconPlus,
  IconRefresh,
  IconRobot,
} from '@/components/icons';
import { useLive } from '@/components/shell/LiveContext';
import { useToast } from '@/components/shell/ToastContext';
import {
  Badge,
  EmptyState,
  Meter,
  Page,
  PageHeader,
  Panel,
  Spinner,
  Tone,
} from '@/components/ui/Primitives';
import { api, ProfileTemplate, TgAccount } from '@/lib/api';
import { accountStatus } from '@/lib/labels';

function statusTone(s: string): Tone {
  if (s === 'active') return 'ok';
  if (s === 'shadow' || s === 'banned') return 'bad';
  if (s === 'paused' || s === 'connecting') return 'warn';
  return 'default';
}

function riskTone(score: number): Tone {
  if (score >= 0.75) return 'bad';
  if (score >= 0.4) return 'warn';
  return 'ok';
}

function templateCaption(templates: ProfileTemplate[], id?: number) {
  const t = templates.find((x) => x.id === id);
  return t ? `${t.name}, ${t.age}` : 'Не выбрана';
}

export default function AccountsPage() {
  const toast = useToast();
  const { refresh: refreshLive } = useLive();
  const [rows, setRows] = useState<TgAccount[]>([]);
  const [templates, setTemplates] = useState<ProfileTemplate[]>([]);
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState<TgAccount | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const [acc, tpl] = await Promise.all([
      api.accounts().catch(() => [] as TgAccount[]),
      api.templates().catch(() => [] as ProfileTemplate[]),
    ]);
    setRows(acc);
    setTemplates(tpl);
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 12000);
    return () => clearInterval(id);
  }, [load]);

  const act = async (id: number, fn: () => Promise<unknown>, okText: string) => {
    setBusy(id);
    try {
      await fn();
      await load();
      await refreshLive();
      if (okText) toast.success(okText);
    } catch (e) {
      toast.error(e, 'Операция не выполнена');
    } finally {
      setBusy(null);
    }
  };

  return (
    <Page>
      <PageHeader
        title="Аккаунты"
        actions={
          <>
            <button type="button" className="cf-btn-secondary" onClick={load}>
              {loading ? <Spinner size={12} /> : <IconRefresh size={13} />}
              Обновить
            </button>
            <button type="button" className="cf-btn-primary" onClick={() => setOpen(true)}>
              <IconPlus size={13} />
              Добавить
            </button>
          </>
        }
      />

      <Panel
        title={`Список · ${rows.length}`}
        action={
          <span className="text-[13px] text-fg-muted">
            {rows.filter((r) => r.status === 'active').length} активны
          </span>
        }
        bodyClassName="p-0"
      >
        {rows.length === 0 ? (
          <EmptyState
            icon={<IconDevice size={18} />}
            title="Нет аккаунтов"
            action={
              <button type="button" className="cf-btn-primary cf-btn-sm" onClick={() => setOpen(true)}>
                <IconPlus size={13} />
                Добавить
              </button>
            }
          />
        ) : (
          <>
            {/* Mobile card list */}
            <div className="grid gap-2 p-3 md:hidden">
              {rows.map((a) => (
                <button
                  key={a.id}
                  type="button"
                  className="w-full rounded-xl border border-border bg-bg p-3 text-left transition-colors hover:bg-bg-subtle active:bg-bg-subtle"
                  onClick={() => setSelected(a)}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-medium truncate">{a.label}</div>
                      <div className="cf-num text-[11px] text-fg-muted">
                        {a.phone ? `+${a.phone.replace(/^\+/, '')}` : 'без номера'}
                      </div>
                    </div>
                    <Badge tone={statusTone(a.status)}>{accountStatus(a.status)}</Badge>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-fg-secondary">
                    <span>
                      {a.template_id
                        ? `📋 ${templateCaption(templates, a.template_id)}`
                        : '⚠️ Анкета не выбрана'}
                    </span>
                    {a.daivinchik_registered && <Badge tone="ok">Дайвинчик</Badge>}
                  </div>
                  <div className="mt-2 flex items-center gap-3 text-[11px] text-fg-muted">
                    <span>{a.likes_sent_today}↑ {a.likes_received_today}↓ {a.mutual_today}♥</span>
                    <span>Риск: {Math.round(a.shadow_score * 100)}%</span>
                  </div>
                  {a.last_error && (
                    <div className="mt-1.5 truncate text-[11px] text-danger">{a.last_error}</div>
                  )}
                </button>
              ))}
            </div>

            {/* Desktop table */}
            <div className="cf-scroll hidden overflow-x-auto md:block">
              <table className="cf-table min-w-[820px]">
                <thead>
                  <tr>
                    <th>Аккаунт</th>
                    <th>Анкета</th>
                    <th>Статус</th>
                    <th className="text-right">Лайки</th>
                    <th className="w-32">Риск бана</th>
                    <th className="text-right">Действия</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((a) => (
                    <tr
                      key={a.id}
                      className="cursor-pointer"
                      onClick={() => setSelected(a)}
                    >
                      <td>
                        <div className="font-medium">{a.label}</div>
                        <div className="cf-num text-[11px] text-fg-muted">
                          {a.phone ? `+${a.phone.replace(/^\+/, '')}` : 'без номера'}
                        </div>
                        {a.last_error && (
                          <div className="mt-1 max-w-sm truncate text-[11px] text-danger">
                            {a.last_error}
                          </div>
                        )}
                      </td>
                      <td>
                        {a.template_id ? (
                          <>
                            <div className="text-[12.5px]">{templateCaption(templates, a.template_id)}</div>
                            {a.daivinchik_registered && (
                              <div className="mt-1.5">
                                <Badge tone="ok">зарегистрирован</Badge>
                              </div>
                            )}
                          </>
                        ) : (
                          <button
                            type="button"
                            className="cf-btn-ghost cf-btn-sm text-accent"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelected(a);
                            }}
                          >
                            <IconPlus size={10} />
                            Выбрать анкету
                          </button>
                        )}
                      </td>
                      <td>
                        <Badge tone={statusTone(a.status)}>{accountStatus(a.status)}</Badge>
                      </td>
                      <td className="cf-num text-right text-fg-secondary">
                        {a.likes_sent_today}↑ {a.likes_received_today}↓ {a.mutual_today}♥
                      </td>
                      <td>
                        <div className="flex items-center gap-2">
                          <span className="cf-num w-8 shrink-0 text-[11.5px] text-fg-tertiary">
                            {Math.round(a.shadow_score * 100)}%
                          </span>
                          <div className="flex-1">
                            <Meter value={a.shadow_score * 100} tone={riskTone(a.shadow_score)} />
                          </div>
                        </div>
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <div className="flex justify-end gap-1">
                          {a.status === 'active' ? (
                            <button
                              type="button"
                              disabled={busy === a.id}
                              className="cf-btn-secondary cf-btn-sm"
                              onClick={() =>
                                act(a.id, () => api.pauseAccount(a.id), 'Аккаунт на паузе')
                              }
                            >
                              {busy === a.id ? <Spinner size={10} /> : <IconPause size={10} />}
                              Пауза
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={busy === a.id}
                              className="cf-btn-accent cf-btn-sm"
                              onClick={() =>
                                act(a.id, () => api.activateAccount(a.id), 'Аккаунт активирован')
                              }
                            >
                              {busy === a.id ? <Spinner size={10} /> : <IconPlay size={10} />}
                              Старт
                            </button>
                          )}
                          {a.daivinchik_registered ? (
                            <button
                              type="button"
                              disabled={busy === a.id}
                              className="cf-btn-ghost cf-btn-sm"
                              onClick={() =>
                                act(
                                  a.id,
                                  async () => {
                                    const r = await api.acceptLikes(a.id);
                                    if (r.accepted === 0) toast.info('Входящих лайков нет');
                                    else
                                      toast.success(
                                        `Принято ${r.accepted}` +
                                          (r.mutual ? `, взаимных ${r.mutual}` : ''),
                                      );
                                  },
                                  '',
                                )
                              }
                            >
                              <IconHeart size={11} />
                              Принять все лайки
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={busy === a.id || !a.template_id}
                              className="cf-btn-ghost cf-btn-sm"
                              title={
                                a.template_id
                                  ? 'Заполнить анкету в Дайвинчике по шаблону'
                                  : 'Сначала выберите шаблон анкеты'
                              }
                              onClick={() =>
                                act(a.id, () => api.registerAccount(a.id), 'Регистрация выполнена')
                              }
                            >
                              <IconRobot size={11} />
                              Регистрация
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Panel>

      {selected && (
        <AccountSheet
          seed={rows.find((r) => r.id === selected.id) ?? selected}
          templates={templates}
          onClose={() => setSelected(null)}
          onChanged={async () => {
            await load();
            await refreshLive();
          }}
        />
      )}

      <AddAccountWizard
        open={open}
        onClose={() => setOpen(false)}
        onCreated={async (acc) => {
          setOpen(false);
          await load();
          await refreshLive();
          setSelected(acc);
        }}
      />
    </Page>
  );
}
