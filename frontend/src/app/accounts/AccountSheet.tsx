'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  IconCamera,
  IconHeart,
  IconOnline,
  IconPause,
  IconPlay,
  IconPlus,
  IconRobot,
  IconTrash,
  IconX,
} from '@/components/icons';
import { useToast } from '@/components/shell/ToastContext';
import {
  Badge,
  Checkbox,
  Field,
  Meter,
  Modal,
  Notice,
  Segmented,
  Select,
  Spinner,
  Tabs,
  Tone,
} from '@/components/ui/Primitives';
import { AntiShadowFields } from '@/components/AntiShadowFields';
import {
  AccountDetail,
  API_URL,
  api,
  ProfileTemplate,
  TgAccount,
} from '@/lib/api';
import { AntiShadowCfg, validateAntiShadow } from '@/lib/antiShadow';
import { accountStatus, swipeAction } from '@/lib/labels';

const EMPTY_TPL = {
  name: '',
  age: 23,
  city: 'Москва',
  bio: '',
  gender: 'female',
  looking_for: 'male',
  photos: [] as string[],
};
const BIO_MAX = 70;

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

function fmtWhen(iso?: string | null) {
  if (!iso) return 'неизвестно';
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return 'неизвестно';
  return d.toLocaleString('ru-RU', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function fmtPhone(raw?: string | null) {
  const digits = (raw || '').replace(/[^\d]/g, '');
  return digits ? `+${digits}` : '';
}

function photoSrc(path: string) {
  if (!path) return '';
  if (path.startsWith('http')) return path;
  return `${API_URL}${path}`;
}

function Stat({ label, value, foot }: { label: string; value: string | number; foot?: string }) {
  return (
    <div className="bg-bg px-3 py-2.5">
      <div className="text-[11px] text-fg-muted">{label}</div>
      <div className="cf-num mt-0.5 text-[18px] font-semibold tracking-tight">{value}</div>
      {foot && <div className="mt-0.5 text-[11px] text-fg-tertiary">{foot}</div>}
    </div>
  );
}

export function AccountSheet({
  seed,
  templates,
  onClose,
  onChanged,
}: {
  seed: TgAccount;
  templates: ProfileTemplate[];
  onClose: () => void;
  onChanged: () => Promise<void>;
}) {
  const toast = useToast();
  const [detail, setDetail] = useState<AccountDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [label, setLabel] = useState(seed.label);
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [about, setAbout] = useState('');
  const [creating, setCreating] = useState(false);
  const [tplForm, setTplForm] = useState(EMPTY_TPL);
  const [tgLoading, setTgLoading] = useState(true);
  const [tab, setTab] = useState<'profile' | 'tpl' | 'ban' | 'activity'>(
    seed.template_id ? 'profile' : 'tpl',
  );
  const [asCustom, setAsCustom] = useState(false);
  const [asCfg, setAsCfg] = useState<AntiShadowCfg | null>(null);
  const photoRef = useRef<HTMLInputElement>(null);
  const tgPhotoRef = useRef<HTMLInputElement>(null);
  const acc = detail ?? (seed as AccountDetail);

  const load = useCallback(async (opts?: { preserveProfile?: boolean }) => {
    setLoading(true);
    setTgLoading(true);
    try {
      const d = await api.accountDetail(seed.id);
      setDetail(d);
      setLabel(d.label);
      if (!opts?.preserveProfile) {
        setFirstName(d.telegram?.first_name || '');
        setLastName(d.telegram?.last_name || '');
        setAbout(d.telegram?.about || '');
      }
      if (d.template) {
        setTplForm({
          name: d.template.name,
          age: d.template.age,
          city: d.template.city,
          bio: d.template.bio,
          gender: d.template.gender,
          looking_for: d.template.looking_for,
          photos: d.template.photos ?? [],
        });
        setCreating(false);
      }
      setAsCustom(!!d.anti_shadow_custom);
      if (d.anti_shadow) {
        setAsCfg(d.anti_shadow);
      } else {
        const g = await api.antiShadow().catch(() => null);
        if (g) setAsCfg(g);
      }
      api
        .accountTelegram(seed.id)
        .then((tg) => {
          setDetail((prev) =>
            prev
              ? {
                  ...prev,
                  telegram: tg,
                  telegram_error: '',
                  phone: tg.phone || prev.phone,
                }
              : prev,
          );
          if (!opts?.preserveProfile) {
            setFirstName(tg.first_name || '');
            setLastName(tg.last_name || '');
            setAbout(tg.about || '');
          }
        })
        .catch(() => {
          setDetail((prev) =>
            prev
              ? { ...prev, telegram_error: prev.telegram_error || 'Сессия недоступна' }
              : prev,
          );
        })
        .finally(() => setTgLoading(false));
    } catch (e) {
      toast.error(e, 'Не удалось загрузить карточку');
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seed.id]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setTab(seed.template_id ? 'profile' : 'tpl');
  }, [seed.id, seed.template_id]);

  const run = async (
    key: string,
    fn: () => Promise<void>,
    okText: string,
    loadOpts?: { preserveProfile?: boolean },
  ) => {
    setBusy(key);
    try {
      await fn();
      await load(loadOpts);
      await onChanged();
      if (okText) toast.success(okText);
    } catch (e) {
      toast.error(e, 'Операция не выполнена');
    } finally {
      setBusy(null);
    }
  };

  const saveProfile = () =>
    run(
      'save',
      async () => {
        const name = firstName.trim();
        if (!name) throw new Error('Укажите имя в Telegram');
        await api.updateAccount(seed.id, {
          label: label.trim() || seed.label,
          phone: acc.phone,
          session_path: acc.session_path,
          template_id: acc.template_id,
        });
        await api.setTelegramName(seed.id, {
          first_name: name,
          last_name: lastName.trim(),
          about: about.trim().slice(0, BIO_MAX),
        });
        setDetail((prev) => {
          if (!prev) return prev;
          const tg = prev.telegram;
          return {
            ...prev,
            telegram: {
              user_id: tg?.user_id ?? 0,
              username: tg?.username ?? '',
              phone: tg?.phone ?? '',
              photo_url: tg?.photo_url ?? '',
              last_online_at: tg?.last_online_at ?? null,
              first_name: name,
              last_name: lastName.trim(),
              about: about.trim().slice(0, BIO_MAX),
            },
          };
        });
      },
      'Профиль сохранён',
      { preserveProfile: true },
    );

  const bindTemplate = (tid: number | undefined) =>
    run(
      'tpl',
      async () => {
        await api.updateAccount(seed.id, {
          label: acc.label,
          phone: acc.phone,
          session_path: acc.session_path,
          template_id: tid,
        });
        if (tid) await api.applyProfile(seed.id);
      },
      tid ? 'Анкета применена в Дайвинчике' : 'Анкета отвязана',
    );

  const saveTemplate = async () => {
    if (!tplForm.name.trim()) {
      toast.error('Укажите имя анкеты');
      return;
    }
    if (tplForm.age < 18 || tplForm.age > 80) {
      toast.error('Возраст должен быть от 18 до 80');
      return;
    }
    setBusy('tplsave');
    try {
      if (acc.template_id && !creating) {
        const saved = await api.updateTemplate(acc.template_id, { ...tplForm, is_active: true });
        const applied = saved.applied ?? [];
        const ok = applied.filter((a) => a.ok);
        const fail = applied.filter((a) => !a.ok && !a.skipped);
        if (fail.length) {
          toast.error(fail.map((a) => `${a.label}: ${a.error}`).join('; '));
        } else if (ok.length) {
          toast.success(`Анкета обновлена в Дайвинчике · ${ok.map((a) => a.label).join(', ')}`);
        } else {
          toast.error(
            applied.find((a) => a.error)?.error || 'Сессия недоступна — анкета в боте не обновлена',
          );
        }
      } else {
        const created = await api.createTemplate({ ...tplForm, is_active: true });
        await api.updateAccount(seed.id, {
          label: acc.label,
          phone: acc.phone,
          session_path: acc.session_path,
          template_id: created.id,
        });
        setCreating(false);
        await api.applyProfile(seed.id);
        toast.success('Анкета сохранена и обновлена в Дайвинчике');
      }
      await load();
      await onChanged();
    } catch (e) {
      toast.error(e, 'Не удалось сохранить анкету в Дайвинчике');
    } finally {
      setBusy(null);
    }
  };

  const onTplPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy('tplphoto');
    try {
      const { path } = await api.uploadPhoto(file);
      setTplForm((f) => ({ ...f, photos: [...f.photos, path] }));
    } catch (err) {
      toast.error(err, 'Не удалось загрузить фото');
    } finally {
      setBusy(null);
      if (photoRef.current) photoRef.current.value = '';
    }
  };

  const onTgPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    await run(
      'tgphoto',
      async () => {
        await api.setTelegramPhoto(seed.id, file);
      },
      'Фото обновлено',
      { preserveProfile: true },
    );
    if (tgPhotoRef.current) tgPhotoRef.current.value = '';
  };

  const acceptLikes = () =>
    run(
      'likes',
      async () => {
        const r = await api.acceptLikes(seed.id);
        if (r.accepted === 0) {
          toast.info('Входящих лайков нет');
        } else {
          toast.success(
            `Принято ${r.accepted}` + (r.mutual ? `, взаимных ${r.mutual}` : ''),
          );
        }
      },
      '',
    );

  const saveAntiShadow = () => {
    if (!asCfg) return;
    if (asCustom) {
      const err = validateAntiShadow(asCfg);
      if (err) {
        toast.error(err);
        return;
      }
    }
    run(
      'as',
      async () => {
        const saved = await api.saveAccountAntiShadow(seed.id, { ...asCfg, custom: asCustom });
        setAsCustom(saved.custom);
        setAsCfg(saved);
      },
      asCustom ? 'Свои лимиты и паузы сохранены' : 'Снова общие настройки анти-бана',
    );
  };

  const tg = acc.telegram;
  const phone = fmtPhone(tg?.phone || acc.phone);
  const lastSeen = tg?.last_online_at || acc.last_ping_at;
  const initials = (firstName || acc.label || '?').slice(0, 2).toUpperCase();

  return (
    <Modal
      open
      onClose={onClose}
      width={720}
      title={
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate">{label || acc.label}</span>
          <Badge tone={statusTone(acc.status)}>{accountStatus(acc.status)}</Badge>
          {acc.daivinchik_registered && <Badge tone="ok">Дайвинчик</Badge>}
        </div>
      }
      footer={
        <>
          <button
            type="button"
            disabled={busy !== null}
            className="cf-btn-secondary text-danger hover:bg-danger/10 mr-auto"
            onClick={() => {
              if (!confirm('Удалить аккаунт и все связанные данные?')) return;
              run('del', async () => {
                await api.deleteAccount(seed.id);
                onClose();
              }, 'Аккаунт удалён');
            }}
          >
            {busy === 'del' ? <Spinner size={12} /> : <IconTrash size={12} />}
            Удалить
          </button>
          {acc.status === 'active' ? (
            <button
              type="button"
              disabled={busy !== null}
              className="cf-btn-secondary"
              onClick={() =>
                run('pause', async () => {
                  await api.pauseAccount(seed.id);
                }, 'На паузе')
              }
            >
              {busy === 'pause' ? <Spinner size={12} /> : <IconPause size={12} />}
              Пауза
            </button>
          ) : (
            <button
              type="button"
              disabled={busy !== null}
              className="cf-btn-accent"
              onClick={() =>
                run('start', async () => {
                  await api.activateAccount(seed.id);
                }, 'Запущен')
              }
            >
              {busy === 'start' ? <Spinner size={12} /> : <IconPlay size={12} />}
              Старт
            </button>
          )}
          {acc.daivinchik_registered ? (
            <button
              type="button"
              disabled={busy !== null}
              className="cf-btn-primary"
              onClick={acceptLikes}
            >
              {busy === 'likes' ? <Spinner size={12} /> : <IconHeart size={13} />}
              Принять все лайки
            </button>
          ) : (
            <button
              type="button"
              disabled={busy !== null || !acc.template_id}
              className="cf-btn-primary"
              title={acc.template_id ? undefined : 'Сначала сохраните анкету'}
              onClick={() =>
                run('reg', async () => {
                  await api.registerAccount(seed.id);
                }, 'Регистрация выполнена')
              }
            >
              {busy === 'reg' ? <Spinner size={12} /> : <IconRobot size={13} />}
              Регистрация
            </button>
          )}
        </>
      }
    >
      {loading && !detail ? (
        <div className="flex items-center gap-2 py-10 text-[13px] text-fg-muted">
          <Spinner size={14} />
          Загружаю…
        </div>
      ) : (
        <div className="grid gap-6">
          {acc.last_error && <Notice tone="bad">{acc.last_error}</Notice>}

          <Tabs
            value={tab}
            onChange={setTab}
            options={[
              { id: 'profile', label: 'Профиль' },
              { id: 'tpl', label: 'Анкета' },
              { id: 'ban', label: 'Анти-бан' },
              { id: 'activity', label: 'Активность' },
            ]}
          />

          {tab === 'profile' && (
          <>
          {!acc.template_id && (
            <Notice tone="warn">
              Анкета не выбрана —{' '}
              <button
                type="button"
                className="underline font-medium"
                onClick={() => setTab('tpl')}
              >
                выбрать анкету
              </button>
            </Notice>
          )}
          <section>
            <div className="flex gap-4">
              <input
                ref={tgPhotoRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={onTgPhoto}
              />
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => tgPhotoRef.current?.click()}
                className="group relative h-[88px] w-[88px] shrink-0 overflow-hidden rounded-2xl border border-border bg-bg-subtle"
                title="Сменить фото"
              >
                {tgLoading ? (
                  <span className="grid h-full place-items-center text-fg-muted">
                    <Spinner size={16} />
                  </span>
                ) : tg?.photo_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={photoSrc(tg.photo_url)} alt="" className="h-full w-full object-cover" />
                ) : (
                  <span className="grid h-full place-items-center text-[18px] font-semibold uppercase text-fg-muted">
                    {initials}
                  </span>
                )}
                <span className="absolute inset-x-0 bottom-0 flex items-center justify-center gap-1 bg-overlay py-1 text-[10px] text-fg-secondary opacity-0 transition-opacity group-hover:opacity-100">
                  {busy === 'tgphoto' ? <Spinner size={10} /> : <IconCamera size={11} />}
                  фото
                </span>
              </button>

              <div className="min-w-0 flex-1">
                <Field label="Название в панели">
                  <input
                    className="cf-input"
                    value={label}
                    onChange={(e) => setLabel(e.target.value)}
                    placeholder="Как называть аккаунт"
                  />
                </Field>
                <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-fg-secondary">
                  <span>{tg?.username ? `@${tg.username}` : 'без username'}</span>
                  {phone && (
                    <>
                      <span className="text-fg-muted">·</span>
                      <span className="cf-num select-all">{phone}</span>
                    </>
                  )}
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[12px] text-fg-muted">
                  <span>
                    Последний раз в сети:{' '}
                    <span className="text-fg-secondary">{fmtWhen(lastSeen)}</span>
                  </span>
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 text-accent hover:underline disabled:opacity-40"
                    disabled={busy !== null}
                    onClick={() =>
                      run(
                        'ping',
                        async () => {
                          await api.pingAccount(seed.id);
                        },
                        'Отмечен в сети',
                      )
                    }
                  >
                    {busy === 'ping' ? <Spinner size={10} /> : <IconOnline size={11} />}
                    обновить
                  </button>
                </div>
                {acc.telegram_error && !tg && !tgLoading && (
                  <p className="mt-1.5 text-[12px] text-danger">{acc.telegram_error}</p>
                )}
                {tgLoading && (
                  <p className="mt-1.5 text-[12px] text-fg-muted">Подключаю сессию…</p>
                )}
              </div>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <Field label="Имя">
                <input
                  className="cf-input"
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                  placeholder="Имя в Telegram"
                />
              </Field>
              <Field label="Фамилия">
                <input
                  className="cf-input"
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                />
              </Field>
              <Field
                label="Био"
                hint={`${about.length}/${BIO_MAX}`}
                className="sm:col-span-2"
              >
                <textarea
                  className="cf-textarea min-h-[72px]"
                  maxLength={BIO_MAX}
                  value={about}
                  onChange={(e) => setAbout(e.target.value.slice(0, BIO_MAX))}
                  placeholder="О себе в Telegram"
                />
              </Field>
            </div>
            <div className="mt-3 flex justify-end">
              <button
                type="button"
                className="cf-btn-secondary cf-btn-sm"
                disabled={busy !== null || !firstName.trim()}
                onClick={saveProfile}
              >
                {busy === 'save' && <Spinner size={11} />}
                Сохранить профиль
              </button>
            </div>
          </section>

          <div className="grid grid-cols-2 overflow-hidden rounded-xl border border-border bg-border md:grid-cols-4">
            <Stat label="Лайки" value={acc.likes_sent_today} />
            <Stat label="Входящие" value={acc.likes_received_today} />
            <Stat label="Взаимные" value={acc.mutual_today} />
            <div className="bg-bg px-3 py-2.5">
              <div className="text-[11px] text-fg-muted">Риск бана</div>
              <div className="cf-num mt-0.5 text-[18px] font-semibold tracking-tight">
                {Math.round(acc.shadow_score * 100)}%
              </div>
              <div className="mt-1.5">
                <Meter value={acc.shadow_score * 100} tone={riskTone(acc.shadow_score)} />
              </div>
            </div>
          </div>
          </>
          )}

          {tab === 'tpl' && (
          <section className="rounded-xl border border-border p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-[13px] font-semibold">Анкета Дайвинчика</h4>
              <button
                type="button"
                className="cf-btn-ghost cf-btn-sm"
                onClick={() => {
                  setCreating(true);
                  setTplForm(EMPTY_TPL);
                }}
              >
                <IconPlus size={12} />
                Новая
              </button>
            </div>
            <Field label="Шаблон" hint="Смена сразу обновляет анкету в боте">
              <Select
                value={acc.template_id}
                allowEmpty
                placeholder="Не выбрана"
                disabled={busy !== null}
                options={templates.map((t) => ({
                  value: t.id,
                  label: `${t.name}, ${t.age}`,
                  hint: t.city,
                }))}
                onChange={(v) => bindTemplate(v)}
              />
            </Field>

            {(creating || acc.template_id) && (
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <Field label="Имя">
                  <input
                    className="cf-input"
                    value={tplForm.name}
                    onChange={(e) => setTplForm({ ...tplForm, name: e.target.value })}
                  />
                </Field>
                <Field label="Возраст">
                  <input
                    className="cf-input"
                    type="number"
                    min={18}
                    max={80}
                    value={tplForm.age}
                    onChange={(e) => setTplForm({ ...tplForm, age: Number(e.target.value) })}
                  />
                </Field>
                <Field label="Город" className="sm:col-span-2">
                  <input
                    className="cf-input"
                    value={tplForm.city}
                    onChange={(e) => setTplForm({ ...tplForm, city: e.target.value })}
                  />
                </Field>
                <Field label="Пол">
                  <Segmented
                    value={tplForm.gender}
                    options={[
                      { id: 'female', label: 'Девушка' },
                      { id: 'male', label: 'Парень' },
                    ]}
                    onChange={(v) => setTplForm({ ...tplForm, gender: v })}
                  />
                </Field>
                <Field label="Кого ищем">
                  <Segmented
                    value={tplForm.looking_for}
                    options={[
                      { id: 'male', label: 'Парней' },
                      { id: 'female', label: 'Девушек' },
                    ]}
                    onChange={(v) => setTplForm({ ...tplForm, looking_for: v })}
                  />
                </Field>
                <Field label="О себе" className="sm:col-span-2">
                  <textarea
                    className="cf-textarea"
                    value={tplForm.bio}
                    onChange={(e) => setTplForm({ ...tplForm, bio: e.target.value })}
                  />
                </Field>
                <div className="sm:col-span-2">
                  <label className="cf-label">Фото</label>
                  <div className="flex flex-wrap items-center gap-2">
                    {tplForm.photos.map((p) => (
                      <div key={p} className="group relative">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={photoSrc(p)}
                          alt=""
                          className="h-14 w-14 rounded-lg border border-border object-cover"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            setTplForm((f) => ({ ...f, photos: f.photos.filter((x) => x !== p) }))
                          }
                          className="absolute -right-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full border border-border bg-bg-elevated text-fg-tertiary hover:text-danger"
                        >
                          <IconX size={11} />
                        </button>
                      </div>
                    ))}
                    <input
                      ref={photoRef}
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={onTplPhoto}
                    />
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => photoRef.current?.click()}
                      className="grid h-14 w-14 place-items-center rounded-lg border border-dashed border-border-strong text-fg-muted transition-colors hover:border-accent-line hover:text-accent"
                    >
                      {busy === 'tplphoto' ? <Spinner size={14} /> : <IconCamera size={16} />}
                    </button>
                  </div>
                </div>
                <div className="sm:col-span-2 flex justify-end">
                  <button
                    type="button"
                    className="cf-btn-secondary cf-btn-sm"
                    disabled={busy !== null}
                    onClick={saveTemplate}
                  >
                    {busy === 'tplsave' && <Spinner size={12} />}
                    {creating || !acc.template_id ? 'Создать и применить' : 'Сохранить в Дайвинчике'}
                  </button>
                </div>
              </div>
            )}
          </section>
          )}

          {tab === 'ban' && (
            <div className="space-y-4">
              <Checkbox
                checked={asCustom}
                onChange={setAsCustom}
                label="Свои лимиты и паузы для этого аккаунта"
              />
              <p className="text-[12.5px] leading-relaxed text-fg-secondary">
                {asCustom
                  ? 'Лайки, входящие и паузы между свайпами действуют только здесь. Остальные аккаунты остаются на общих настройках.'
                  : 'Сейчас действуют общие настройки анти-бана.'}{' '}
                <Link href="/settings" className="text-accent no-underline hover:underline">
                  Открыть общие
                </Link>
              </p>
              {asCfg ? (
                <AntiShadowFields
                  cfg={asCfg}
                  onChange={setAsCfg}
                  disabled={!asCustom}
                />
              ) : (
                <div className="flex items-center gap-2 py-6 text-[13px] text-fg-muted">
                  <Spinner size={14} />
                  Загружаю лимиты…
                </div>
              )}
              <div className="flex justify-end">
                <button
                  type="button"
                  className="cf-btn-primary cf-btn-sm"
                  disabled={busy !== null || !asCfg}
                  onClick={saveAntiShadow}
                >
                  {busy === 'as' && <Spinner size={12} />}
                  Сохранить
                </button>
              </div>
            </div>
          )}

          {tab === 'activity' && (
          <section>
            <h4 className="mb-3 text-[13px] font-semibold">Активность</h4>
            <div className="grid gap-3 md:grid-cols-2">
              <div className="overflow-hidden rounded-xl border border-border">
                <div className="border-b border-border-soft px-3 py-2 text-[12px] font-medium">
                  Свайпы
                </div>
                {(acc.recent_swipes ?? []).length === 0 ? (
                  <p className="px-3 py-5 text-[12px] text-fg-muted">Пока пусто</p>
                ) : (
                  <ul className="divide-y divide-border-soft">
                    {(acc.recent_swipes ?? []).map((s) => (
                      <li key={s.id} className="flex items-center justify-between gap-2 px-3 py-2">
                        <span className="min-w-0 truncate text-[12.5px]">
                          {s.profile_name || '—'}
                        </span>
                        <span className="shrink-0 text-[11px] text-fg-muted">
                          {swipeAction(s.action)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="overflow-hidden rounded-xl border border-border">
                <div className="flex items-center justify-between border-b border-border-soft px-3 py-2">
                  <span className="text-[12px] font-medium">Чаты · {acc.leads_total ?? 0}</span>
                  <Link href="/leads" className="text-[11px] text-accent no-underline hover:underline">
                    все
                  </Link>
                </div>
                {(acc.recent_leads ?? []).length === 0 ? (
                  <p className="px-3 py-5 text-[12px] text-fg-muted">Пока пусто</p>
                ) : (
                  <ul className="divide-y divide-border-soft">
                    {(acc.recent_leads ?? []).map((l) => (
                      <li key={l.id}>
                        <Link
                          href={`/leads?id=${l.id}`}
                          className="flex items-center justify-between gap-2 px-3 py-2 hover:bg-bg-rail"
                        >
                          <span className="min-w-0 truncate text-[12.5px]">
                            {l.tg_username ? `@${l.tg_username}` : l.display_name}
                          </span>
                          <span className="shrink-0 text-[11px] text-fg-muted">
                            {l.message_count} сообщ.
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </section>
          )}
        </div>
      )}
    </Modal>
  );
}
