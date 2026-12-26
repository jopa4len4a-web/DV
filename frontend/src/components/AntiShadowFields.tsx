'use client';

import { Field, Panel, Segmented } from '@/components/ui/Primitives';
import {
  ANTI_SHADOW_PRESETS,
  AntiShadowCfg,
  AntiShadowPreset,
  detectAntiShadowPreset,
} from '@/lib/antiShadow';

export function AntiShadowFields({
  cfg,
  onChange,
  disabled,
  section = 'all',
  showPreset = true,
}: {
  cfg: AntiShadowCfg;
  onChange: (next: AntiShadowCfg) => void;
  disabled?: boolean;
  section?: 'all' | 'limits' | 'pauses';
  showPreset?: boolean;
}) {
  const preset = detectAntiShadowPreset(cfg);

  const patch = (next: Partial<AntiShadowCfg>) => onChange({ ...cfg, ...next });

  const applyPreset = (p: AntiShadowPreset) => {
    if (p === 'custom') return;
    onChange(ANTI_SHADOW_PRESETS[p]);
  };

  const num = (key: keyof AntiShadowCfg, label: string) => (
    <Field label={label}>
      <input
        className="cf-input cf-num"
        type="number"
        min={0}
        disabled={disabled}
        value={cfg[key] ?? ''}
        onChange={(e) => patch({ [key]: Number(e.target.value) } as Partial<AntiShadowCfg>)}
      />
    </Field>
  );

  const limits = (
    <div className="grid gap-4 sm:grid-cols-3">
      {num('max_likes_per_hour', 'Лайков в час')}
      {num('max_likes_per_day', 'Лайков в сутки')}
      {num('max_incoming_per_hour', 'Входящих в час')}
    </div>
  );

  const pauses = (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        {num('swipe_delay_min_sec', 'Пауза свайпа, от (сек)')}
        {num('swipe_delay_max_sec', 'Пауза свайпа, до (сек)')}
        {num('session_break_min_sec', 'Перерыв, от (сек)')}
        {num('session_break_max_sec', 'Перерыв, до (сек)')}
      </div>
      <div className="mt-4 max-w-xs">
        <Field label="Часы работы">
          <input
            className="cf-input cf-num"
            disabled={disabled}
            value={cfg.daily_active_hours}
            onChange={(e) => patch({ daily_active_hours: e.target.value })}
            placeholder="9-23"
          />
        </Field>
      </div>
    </>
  );

  const presetBar = showPreset ? (
    <Segmented<AntiShadowPreset>
      value={preset}
      onChange={applyPreset}
      options={[
        { id: 'safe', label: 'Осторожный' },
        { id: 'balanced', label: 'Баланс' },
        { id: 'aggressive', label: 'Быстрый' },
      ]}
    />
  ) : null;

  if (section === 'limits') {
    return (
      <Panel title="Лимиты" action={!disabled && showPreset ? presetBar : undefined}>
        {limits}
      </Panel>
    );
  }
  if (section === 'pauses') {
    return <Panel title="Паузы">{pauses}</Panel>;
  }

  return (
    <div className="space-y-4">
      <Panel title="Лимиты" action={!disabled && showPreset ? presetBar : undefined}>
        {limits}
      </Panel>
      <Panel title="Паузы">{pauses}</Panel>
    </div>
  );
}
