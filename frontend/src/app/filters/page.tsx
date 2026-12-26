'use client';

import { useCallback, useEffect, useState } from 'react';
import { IconPlus, IconSliders, IconX } from '@/components/icons';
import { useToast } from '@/components/shell/ToastContext';
import {
  Badge,
  Checkbox,
  EmptyState,
  Field,
  Modal,
  Page,
  PageHeader,
  Panel,
  Spinner,
} from '@/components/ui/Primitives';
import { api, FilterRule } from '@/lib/api';

const EMPTY = {
  name: 'Основной фильтр',
  min_age: 20,
  max_age: 32,
  cities: [] as string[],
  skip_keywords: ['реклама', 'заработок', 'инвестиции'],
  require_photo: true,
  is_active: true,
};

function TagInput({
  value,
  onChange,
  placeholder,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  placeholder: string;
}) {
  const [draft, setDraft] = useState('');

  const add = () => {
    const v = draft.trim();
    if (!v || value.includes(v)) {
      setDraft('');
      return;
    }
    onChange([...value, v]);
    setDraft('');
  };

  return (
    <div>
      <div className="flex gap-1.5">
        <input
          className="cf-input"
          placeholder={placeholder}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ',') {
              e.preventDefault();
              add();
            }
          }}
        />
        <button type="button" className="cf-btn-secondary" onClick={add}>
          <IconPlus size={13} />
        </button>
      </div>
      {value.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {value.map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => onChange(value.filter((x) => x !== v))}
              className="cf-badge transition-colors hover:border-danger hover:text-danger"
            >
              {v}
              <IconX size={10} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function FiltersPage() {
  const toast = useToast();
  const [rows, setRows] = useState<FilterRule[]>([]);
  const [form, setForm] = useState(EMPTY);
  const [editId, setEditId] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setRows(await api.filters().catch(() => [] as FilterRule[]));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openNew = () => {
    setForm(EMPTY);
    setEditId(null);
    setOpen(true);
  };

  const openEdit = (f: FilterRule) => {
    setForm({
      name: f.name,
      min_age: f.min_age,
      max_age: f.max_age,
      cities: f.cities ?? [],
      skip_keywords: f.skip_keywords ?? [],
      require_photo: f.require_photo,
      is_active: f.is_active,
    });
    setEditId(f.id);
    setOpen(true);
  };

  const save = async () => {
    if (!form.name.trim()) {
      toast.error('Укажите название правила');
      return;
    }
    if (form.min_age < 18) {
      toast.error('Минимальный возраст не может быть меньше 18');
      return;
    }
    if (form.min_age > form.max_age) {
      toast.error('Минимальный возраст больше максимального');
      return;
    }
    setSaving(true);
    try {
      if (editId) await api.updateFilter(editId, form);
      else await api.createFilter(form);
      setOpen(false);
      await load();
      toast.success(editId ? 'Правило обновлено' : 'Правило создано');
    } catch (e) {
      toast.error(e, 'Не удалось сохранить правило');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Page>
      <PageHeader
        title="Фильтры"
        actions={
          <button type="button" className="cf-btn-primary" onClick={openNew}>
            <IconPlus size={13} />
            Новое правило
          </button>
        }
      />

      {rows.length === 0 ? (
        <Panel bodyClassName="p-0">
          <EmptyState
            icon={<IconSliders size={17} />}
            title="Нет правил"
            action={
              <button type="button" className="cf-btn-primary cf-btn-sm" onClick={openNew}>
                <IconPlus size={12} />
                Создать
              </button>
            }
          />
        </Panel>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {rows.map((f) => (
            <Panel
              key={f.id}
              title={f.name}
              action={
                <Badge tone={f.is_active ? 'ok' : 'default'}>
                  {f.is_active ? 'активно' : 'выкл'}
                </Badge>
              }
            >
              <div className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-[12.5px]">
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-fg-muted">Возраст</div>
                  <div className="cf-num mt-0.5">
                    {f.min_age}–{f.max_age}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-fg-muted">Фото</div>
                  <div className="mt-0.5">{f.require_photo ? 'обязательно' : 'не важно'}</div>
                </div>
              </div>

              <div className="mt-3">
                <div className="mb-1.5 text-[11px] uppercase tracking-wider text-fg-muted">
                  Города
                </div>
                {f.cities?.length ? (
                  <div className="flex flex-wrap gap-1.5">
                    {f.cities.map((c) => (
                      <span key={c} className="cf-badge">
                        {c}
                      </span>
                    ))}
                  </div>
                ) : (
                  <span className="text-[12.5px] text-fg-tertiary">любые</span>
                )}
              </div>

              <div className="mt-3">
                <div className="mb-1.5 text-[11px] uppercase tracking-wider text-fg-muted">
                  Стоп-слова
                </div>
                {f.skip_keywords?.length ? (
                  <div className="flex flex-wrap gap-1.5">
                    {f.skip_keywords.map((k) => (
                      <span key={k} className="cf-badge cf-badge-bad">
                        {k}
                      </span>
                    ))}
                  </div>
                ) : (
                  <span className="text-[12.5px] text-fg-tertiary">нет</span>
                )}
              </div>

              <div className="mt-3.5 border-t border-border-soft pt-3">
                <button
                  type="button"
                  className="cf-btn-secondary cf-btn-sm"
                  onClick={() => openEdit(f)}
                >
                  Изменить
                </button>
              </div>
            </Panel>
          ))}
        </div>
      )}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={editId ? 'Изменить правило' : 'Новое правило'}
        width={540}
        footer={
          <>
            <button type="button" className="cf-btn-ghost" onClick={() => setOpen(false)}>
              Отмена
            </button>
            <button type="button" className="cf-btn-primary" disabled={saving} onClick={save}>
              {saving && <Spinner size={12} />}
              Сохранить
            </button>
          </>
        }
      >
        <div className="grid gap-4">
          <Field label="Название">
            <input
              className="cf-input"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </Field>

          <div className="grid grid-cols-2 gap-4">
            <Field label="Возраст от">
              <input
                className="cf-input"
                type="number"
                min={18}
                max={80}
                value={form.min_age}
                onChange={(e) => setForm({ ...form, min_age: Number(e.target.value) })}
              />
            </Field>
            <Field label="Возраст до">
              <input
                className="cf-input"
                type="number"
                min={18}
                max={80}
                value={form.max_age}
                onChange={(e) => setForm({ ...form, max_age: Number(e.target.value) })}
              />
            </Field>
          </div>

          <Field label="Города">
            <TagInput
              value={form.cities}
              onChange={(cities) => setForm({ ...form, cities })}
              placeholder="Москва, Enter для добавления"
            />
          </Field>

          <Field label="Стоп-слова">
            <TagInput
              value={form.skip_keywords}
              onChange={(skip_keywords) => setForm({ ...form, skip_keywords })}
              placeholder="реклама"
            />
          </Field>

          <div className="space-y-2.5 rounded-lg border border-border bg-bg-subtle p-3">
            <Checkbox
              checked={form.require_photo}
              onChange={(v) => setForm({ ...form, require_photo: v })}
              label="Лайкать только анкеты с фото"
            />
            <Checkbox
              checked={form.is_active}
              onChange={(v) => setForm({ ...form, is_active: v })}
              label="Правило активно"
            />
          </div>
        </div>
      </Modal>
    </Page>
  );
}
