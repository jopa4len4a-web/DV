'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { IconCamera, IconCard, IconPlus, IconTrash, IconX } from '@/components/icons';
import { useToast } from '@/components/shell/ToastContext';
import {
  Badge,
  EmptyState,
  Field,
  Modal,
  Page,
  PageHeader,
  Panel,
  Segmented,
  Select,
  Spinner,
} from '@/components/ui/Primitives';
import { api, ProfileApply, ProfileTemplate, TgAccount } from '@/lib/api';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

const EMPTY = {
  name: '',
  age: 23,
  city: 'Москва',
  bio: '',
  gender: 'female',
  looking_for: 'male',
  photos: [] as string[],
};

function accountPhone(phone?: string) {
  if (!phone) return '';
  return `+${phone.replace(/^\+/, '')}`;
}

function accountLine(t: ProfileTemplate) {
  const accs = t.bound_accounts ?? [];
  if (!accs.length) return 'Не привязана к аккаунту';
  return accs
    .map((a) => {
      const phone = a.phone ? ` · ${accountPhone(a.phone)}` : '';
      return `${a.label}${phone}`;
    })
    .join(', ');
}

function toastApply(
  toast: { success: (t: string) => void; error: (e: unknown, f?: string) => void },
  applied: ProfileApply[] | undefined,
) {
  const rows = applied ?? [];
  const ok = rows.filter((a) => a.ok);
  const fail = rows.filter((a) => !a.ok && !a.skipped);
  const skipped = rows.filter((a) => a.skipped);
  if (fail.length) {
    toast.error(fail.map((a) => `${a.label}: ${a.error || 'ошибка'}`).join('; '));
    return;
  }
  if (ok.length) {
    toast.success(`Шаблон сохранён · в Дайвинчике: ${ok.map((a) => a.label).join(', ')}`);
    return;
  }
  if (skipped.length) {
    toast.success(
      `Шаблон сохранён. В Дайвинчике не обновлён: ${skipped.map((a) => a.label).join(', ')}`,
    );
    return;
  }
  toast.success('Шаблон сохранён');
}

function toastBind(
  toast: { success: (t: string) => void; error: (e: unknown, f?: string) => void },
  applied: ProfileApply[] | undefined,
  label: string,
) {
  const rows = applied ?? [];
  const ok = rows.filter((a) => a.ok);
  const fail = rows.filter((a) => !a.ok && !a.skipped);
  const skipped = rows.filter((a) => a.skipped);
  if (fail.length) {
    toast.error(fail.map((a) => `${a.label}: ${a.error || 'ошибка'}`).join('; '));
    return;
  }
  if (ok.length) {
    toast.success(`Привязана · в Дайвинчике: ${ok.map((a) => a.label).join(', ')}`);
    return;
  }
  if (skipped.length) {
    toast.success(`Привязана к ${label}. В Дайвинчике не обновлена`);
    return;
  }
  toast.success(`Привязана к ${label}`);
}

export default function TemplatesPage() {
  const toast = useToast();
  const [rows, setRows] = useState<ProfileTemplate[]>([]);
  const [accounts, setAccounts] = useState<TgAccount[]>([]);
  const [form, setForm] = useState(EMPTY);
  const [bindAccountId, setBindAccountId] = useState<number | undefined>();
  const [editId, setEditId] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [confirmId, setConfirmId] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    const [tpl, acc] = await Promise.all([
      api.templates().catch(() => [] as ProfileTemplate[]),
      api.accounts().catch(() => [] as TgAccount[]),
    ]);
    setRows(tpl);
    setAccounts(acc);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openNew = () => {
    setForm(EMPTY);
    setBindAccountId(undefined);
    setEditId(null);
    setOpen(true);
  };

  const openEdit = (t: ProfileTemplate) => {
    setForm({
      name: t.name,
      age: t.age,
      city: t.city,
      bio: t.bio,
      gender: t.gender,
      looking_for: t.looking_for,
      photos: t.photos ?? [],
    });
    setBindAccountId(t.bound_accounts?.[0]?.id);
    setEditId(t.id);
    setOpen(true);
  };

  const bindTo = async (tid: number, accountId: number | undefined) => {
    if (!accountId) return;
    const acc = accounts.find((a) => a.id === accountId);
    setBusyKey(`bind-${tid}-${accountId}`);
    try {
      const saved = await api.bindTemplate(tid, accountId);
      await load();
      toastBind(toast, saved.applied, acc?.label || 'аккаунт');
    } catch (e) {
      toast.error(e, 'Не удалось привязать анкету');
    } finally {
      setBusyKey(null);
    }
  };

  const unbindFrom = async (tid: number, accountId: number) => {
    setBusyKey(`unbind-${tid}-${accountId}`);
    try {
      await api.unbindTemplate(tid, accountId);
      await load();
      toast.success('Анкета отвязана');
    } catch (e) {
      toast.error(e, 'Не удалось отвязать анкету');
    } finally {
      setBusyKey(null);
    }
  };

  const save = async () => {
    if (!form.name.trim()) {
      toast.error('Укажите имя анкеты');
      return;
    }
    if (form.age < 18 || form.age > 80) {
      toast.error('Возраст должен быть от 18 до 80');
      return;
    }
    setSaving(true);
    try {
      if (editId) {
        const saved = await api.updateTemplate(editId, form);
        const already = (saved.bound_accounts ?? []).some((a) => a.id === bindAccountId);
        if (bindAccountId && !already) {
          const bound = await api.bindTemplate(editId, bindAccountId);
          await load();
          setOpen(false);
          setForm(EMPTY);
          setBindAccountId(undefined);
          setEditId(null);
          toastBind(
            toast,
            bound.applied,
            accounts.find((a) => a.id === bindAccountId)?.label || 'аккаунт',
          );
          return;
        }
        setOpen(false);
        setForm(EMPTY);
        setBindAccountId(undefined);
        setEditId(null);
        await load();
        toastApply(toast, saved.applied);
      } else {
        const created = await api.createTemplate(form);
        if (bindAccountId) {
          const bound = await api.bindTemplate(created.id, bindAccountId);
          setOpen(false);
          setForm(EMPTY);
          setBindAccountId(undefined);
          setEditId(null);
          await load();
          toastBind(
            toast,
            bound.applied,
            accounts.find((a) => a.id === bindAccountId)?.label || 'аккаунт',
          );
        } else {
          setOpen(false);
          setForm(EMPTY);
          setBindAccountId(undefined);
          setEditId(null);
          await load();
          toast.success('Шаблон создан');
        }
      }
    } catch (e) {
      toast.error(e, 'Не удалось сохранить шаблон');
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (confirmId == null) return;
    try {
      await api.deleteTemplate(confirmId);
      setConfirmId(null);
      await load();
      toast.success('Шаблон удалён');
    } catch (e) {
      toast.error(e, 'Не удалось удалить шаблон');
    }
  };

  const onPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      toast.error('Нужен файл изображения');
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      toast.error('Фото больше 10 МБ — сожмите его');
      return;
    }
    setUploading(true);
    try {
      const { path } = await api.uploadPhoto(file);
      setForm((f) => ({ ...f, photos: [...f.photos, path] }));
    } catch (err) {
      toast.error(err, 'Не удалось загрузить фото');
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const dropPhoto = (p: string) =>
    setForm((f) => ({ ...f, photos: f.photos.filter((x) => x !== p) }));

  const accountOptions = (excludeIds: number[] = [], currentTid?: number | null) =>
    accounts
      .filter((a) => !excludeIds.includes(a.id))
      .map((a) => ({
        value: a.id,
        label: a.label,
        hint:
          a.template_id && a.template_id !== currentTid
            ? 'другая анкета'
            : a.phone
              ? accountPhone(a.phone)
              : undefined,
      }));

  return (
    <Page>
      <PageHeader
        title="Анкеты"
        actions={
          <button type="button" className="cf-btn-primary" onClick={openNew}>
            <IconPlus size={13} />
            Новый шаблон
          </button>
        }
      />

      {rows.length === 0 ? (
        <Panel bodyClassName="p-0">
          <EmptyState
            icon={<IconCard size={17} />}
            title="Нет шаблонов"
            action={
              <button type="button" className="cf-btn-primary cf-btn-sm" onClick={openNew}>
                <IconPlus size={12} />
                Создать
              </button>
            }
          />
        </Panel>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {rows.map((t) => {
            const bound = t.bound_accounts ?? [];
            const boundIds = bound.map((a) => a.id);
            const free = accountOptions(boundIds, t.id);
            const busy = busyKey?.startsWith(`bind-${t.id}-`) || busyKey?.startsWith(`unbind-${t.id}-`);
            return (
              <article key={t.id} className="cf-panel group bg-bg-elevated">
                <div className="relative h-36 border-b border-border-soft bg-bg-subtle">
                  {t.photos?.[0] ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={`${API}${t.photos[0]}`}
                      alt=""
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <div className="grid h-full place-items-center text-fg-muted">
                      <IconCamera size={20} />
                    </div>
                  )}
                  {(t.photos?.length ?? 0) > 1 && (
                    <span className="absolute bottom-2 right-2 rounded bg-overlay px-1.5 py-0.5 text-[10.5px] text-fg-secondary">
                      +{t.photos.length - 1}
                    </span>
                  )}
                </div>
                <div className="p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="truncate text-[13.5px] font-semibold">
                        {t.name}, {t.age}
                      </h3>
                      <p className="truncate text-[11.5px] text-fg-muted">{t.city}</p>
                    </div>
                    <Badge tone={t.is_active ? 'ok' : 'default'}>
                      {t.is_active ? 'активен' : 'выкл'}
                    </Badge>
                  </div>
                  <p className="mt-2.5 line-clamp-3 min-h-[3.2em] text-[12px] leading-relaxed text-fg-secondary">
                    {t.bio || 'Без описания'}
                  </p>
                  <div className="mt-3 border-t border-border-soft pt-3">
                    <p className="mb-1.5 text-[11px] font-medium text-fg-muted">Аккаунт</p>
                    {bound.length > 0 && (
                      <div className="mb-2 flex flex-wrap gap-1.5">
                        {bound.map((a) => (
                          <button
                            key={a.id}
                            type="button"
                            disabled={!!busy}
                            title="Отвязать"
                            onClick={() => unbindFrom(t.id, a.id)}
                            className="cf-badge cf-badge-accent inline-flex items-center gap-1"
                          >
                            {a.label}
                            <IconX size={10} />
                          </button>
                        ))}
                      </div>
                    )}
                    {accounts.length === 0 ? (
                      <p className="text-[11.5px] text-fg-muted">Сначала добавьте аккаунт</p>
                    ) : free.length === 0 ? (
                      <p className="text-[11.5px] text-fg-muted">Все аккаунты уже привязаны</p>
                    ) : (
                      <Select
                        size="sm"
                        value={undefined}
                        placeholder="Привязать аккаунт"
                        disabled={!!busy}
                        options={free}
                        onChange={(v) => bindTo(t.id, v)}
                      />
                    )}
                  </div>
                  <div className="mt-3 flex items-center gap-1.5">
                    <button
                      type="button"
                      className="cf-btn-secondary cf-btn-sm"
                      onClick={() => openEdit(t)}
                    >
                      Изменить
                    </button>
                    <span className="ml-auto text-[11px] text-fg-muted">
                      ищет {t.looking_for === 'male' ? 'парней' : 'девушек'}
                    </span>
                    <button
                      type="button"
                      className="cf-icon-btn hover:text-danger"
                      title="Удалить"
                      onClick={() => setConfirmId(t.id)}
                    >
                      <IconTrash size={14} />
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={
          editId
            ? `Изменить шаблон${
                rows.find((t) => t.id === editId)?.bound_accounts?.length
                  ? ` · ${accountLine(rows.find((t) => t.id === editId)!)}`
                  : ''
              }`
            : 'Новый шаблон'
        }
        width={560}
        footer={
          <>
            <button type="button" className="cf-btn-ghost" onClick={() => setOpen(false)}>
              Отмена
            </button>
            <button type="button" className="cf-btn-primary" disabled={saving} onClick={save}>
              {saving && <Spinner size={12} />}
              {editId ? 'Сохранить в Дайвинчике' : 'Сохранить'}
            </button>
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Имя">
            <input
              className="cf-input"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </Field>
          <Field label="Возраст">
            <input
              className="cf-input"
              type="number"
              min={18}
              max={80}
              value={form.age}
              onChange={(e) => setForm({ ...form, age: Number(e.target.value) })}
            />
          </Field>
          <Field label="Город">
            <input
              className="cf-input"
              value={form.city}
              onChange={(e) => setForm({ ...form, city: e.target.value })}
            />
          </Field>
          <Field label="Пол анкеты">
            <Segmented
              value={form.gender}
              options={[
                { id: 'female', label: 'Девушка' },
                { id: 'male', label: 'Парень' },
              ]}
              onChange={(v) => setForm({ ...form, gender: v })}
            />
          </Field>
          <Field
            label="Аккаунт"
            hint="Привязка сразу отправит анкету в Дайвинчик"
            className="sm:col-span-2"
          >
            {accounts.length === 0 ? (
              <p className="text-[12.5px] text-fg-muted">Сначала добавьте аккаунт</p>
            ) : (
              <Select
                value={bindAccountId}
                allowEmpty
                placeholder="Не привязывать"
                options={accountOptions([], editId)}
                onChange={(v) => setBindAccountId(v)}
              />
            )}
          </Field>
          <Field label="Кого ищем" className="sm:col-span-2">
            <Segmented
              value={form.looking_for}
              options={[
                { id: 'male', label: 'Парней' },
                { id: 'female', label: 'Девушек' },
              ]}
              onChange={(v) => setForm({ ...form, looking_for: v })}
            />
          </Field>
          <Field label="Описание" className="sm:col-span-2">
            <textarea
              className="cf-textarea"
              value={form.bio}
              onChange={(e) => setForm({ ...form, bio: e.target.value })}
            />
          </Field>
        </div>

        <div className="mt-4">
          <label className="cf-label">Фотографии</label>
          <div className="flex flex-wrap items-center gap-2">
            {form.photos.map((p) => (
              <div key={p} className="group relative">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={`${API}${p}`}
                  alt=""
                  className="h-16 w-16 rounded-md border border-border object-cover"
                />
                <button
                  type="button"
                  onClick={() => dropPhoto(p)}
                  className="absolute -right-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full border border-border bg-bg-elevated text-fg-tertiary hover:text-danger"
                >
                  <IconX size={11} />
                </button>
              </div>
            ))}
            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={onPhoto}
            />
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileRef.current?.click()}
              className="grid h-16 w-16 place-items-center rounded-md border border-dashed border-border-strong text-fg-muted transition-colors hover:border-accent-line hover:text-accent"
            >
              {uploading ? <Spinner size={14} /> : <IconCamera size={17} />}
            </button>
          </div>
        </div>
      </Modal>

      <Modal
        open={confirmId != null}
        onClose={() => setConfirmId(null)}
        title="Удалить шаблон?"
        width={400}
        footer={
          <>
            <button type="button" className="cf-btn-ghost" onClick={() => setConfirmId(null)}>
              Отмена
            </button>
            <button type="button" className="cf-btn-danger" onClick={remove}>
              <IconTrash size={12} />
              Удалить
            </button>
          </>
        }
      >
        <p className="text-[12.5px] leading-relaxed text-fg-secondary">
          Шаблон{' '}
          <strong className="text-fg">
            {rows.find((t) => t.id === confirmId)?.name ?? ''}
          </strong>{' '}
          будет удалён. Аккаунты, к которым он привязан, останутся без анкеты — им нужно будет
          выбрать другую перед регистрацией.
        </p>
      </Modal>
    </Page>
  );
}
