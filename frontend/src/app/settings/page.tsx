'use client';

import { useCallback, useEffect, useState } from 'react';
import { IconCheck, IconRefresh } from '@/components/icons';
import { AntiShadowFields } from '@/components/AntiShadowFields';
import { useToast } from '@/components/shell/ToastContext';
import { Page, PageHeader, Spinner, Tabs } from '@/components/ui/Primitives';
import { api } from '@/lib/api';
import {
  AntiShadowCfg,
  detectAntiShadowPreset,
  validateAntiShadow,
} from '@/lib/antiShadow';

type Section = 'limits' | 'pauses';

export default function SettingsPage() {
  const toast = useToast();
  const [cfg, setCfg] = useState<AntiShadowCfg | null>(null);
  const [section, setSection] = useState<Section>('limits');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  const load = useCallback(async () => {
    try {
      const r = (await api.antiShadow()) as AntiShadowCfg;
      setCfg(r);
    } catch (e) {
      toast.error(e, 'Не удалось загрузить настройки');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const save = async () => {
    if (!cfg) return;
    const err = validateAntiShadow(cfg);
    if (err) {
      toast.error(err);
      return;
    }
    setSaving(true);
    try {
      await api.saveAntiShadow(cfg);
      setSaved(true);
      setTimeout(() => setSaved(false), 2200);
      toast.success('Общие настройки применены — перезапуск не требуется');
    } catch (e) {
      toast.error(e, 'Не удалось сохранить настройки');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Page>
      <PageHeader
        title="Анти-бан"
        lede="Общие лимиты и паузы для всех аккаунтов. В карточке аккаунта их можно переопределить."
        actions={
          <>
            <button type="button" className="cf-btn-secondary" onClick={load}>
              <IconRefresh size={13} />
              Сбросить
            </button>
            <button type="button" className="cf-btn-primary" disabled={saving || !cfg} onClick={save}>
              {saving ? <Spinner size={12} /> : saved ? <IconCheck size={12} /> : null}
              {saved ? 'Сохранено' : 'Сохранить'}
            </button>
          </>
        }
      />

      {!cfg ? (
        <div className="flex items-center gap-2 py-16 text-fg-tertiary">
          <Spinner size={14} />
          <span className="text-[14px]">Загрузка…</span>
        </div>
      ) : (
        <div className="space-y-5">
          <Tabs<Section>
            value={section}
            onChange={setSection}
            options={[
              { id: 'limits', label: 'Лимиты' },
              { id: 'pauses', label: 'Паузы' },
            ]}
          />
          <AntiShadowFields
            cfg={cfg}
            onChange={setCfg}
            section={section}
            showPreset={section === 'limits'}
          />
          {detectAntiShadowPreset(cfg) === 'custom' && section === 'limits' && (
            <p className="text-[12px] text-fg-muted">Свой набор — не совпадает с готовым профилем.</p>
          )}
        </div>
      )}
    </Page>
  );
}
