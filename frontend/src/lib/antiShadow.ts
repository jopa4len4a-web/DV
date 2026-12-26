export type AntiShadowCfg = {
  max_likes_per_hour: number;
  max_likes_per_day: number;
  max_incoming_per_hour: number;
  swipe_delay_min_sec: number;
  swipe_delay_max_sec: number;
  session_break_min_sec: number;
  session_break_max_sec: number;
  daily_active_hours: string;
};

export type AntiShadowPreset = 'safe' | 'balanced' | 'aggressive' | 'custom';

export const ANTI_SHADOW_PRESETS: Record<Exclude<AntiShadowPreset, 'custom'>, AntiShadowCfg> = {
  safe: {
    max_likes_per_hour: 14,
    max_likes_per_day: 70,
    max_incoming_per_hour: 8,
    swipe_delay_min_sec: 18,
    swipe_delay_max_sec: 70,
    session_break_min_sec: 300,
    session_break_max_sec: 900,
    daily_active_hours: '10-22',
  },
  balanced: {
    max_likes_per_hour: 25,
    max_likes_per_day: 120,
    max_incoming_per_hour: 15,
    swipe_delay_min_sec: 8,
    swipe_delay_max_sec: 45,
    session_break_min_sec: 120,
    session_break_max_sec: 420,
    daily_active_hours: '9-23',
  },
  aggressive: {
    max_likes_per_hour: 40,
    max_likes_per_day: 200,
    max_incoming_per_hour: 25,
    swipe_delay_min_sec: 5,
    swipe_delay_max_sec: 24,
    session_break_min_sec: 60,
    session_break_max_sec: 240,
    daily_active_hours: '8-24',
  },
};

export function detectAntiShadowPreset(cfg: AntiShadowCfg): AntiShadowPreset {
  for (const [name, preset] of Object.entries(ANTI_SHADOW_PRESETS)) {
    const same = (Object.keys(preset) as (keyof AntiShadowCfg)[]).every(
      (k) => `${cfg[k]}` === `${preset[k]}`,
    );
    if (same) return name as AntiShadowPreset;
  }
  return 'custom';
}

export function validateAntiShadow(cfg: AntiShadowCfg): string | null {
  if (cfg.max_likes_per_hour < 1 || cfg.max_likes_per_day < 1) {
    return 'Лимиты лайков должны быть больше нуля';
  }
  if (cfg.max_likes_per_hour > cfg.max_likes_per_day) {
    return 'Лимит в час не может превышать лимит в сутки';
  }
  if (cfg.swipe_delay_min_sec > cfg.swipe_delay_max_sec) {
    return 'Минимальная пауза больше максимальной';
  }
  if (cfg.session_break_min_sec > cfg.session_break_max_sec) {
    return 'Минимальный перерыв больше максимального';
  }
  const hours = cfg.daily_active_hours.match(/^(\d{1,2})\s*-\s*(\d{1,2})$/);
  if (!hours) return 'Активные часы указываются в формате 9-23';
  const [from, to] = [Number(hours[1]), Number(hours[2])];
  if (from >= to || to > 24) {
    return 'Начало активных часов должно быть раньше конца, максимум 24';
  }
  return null;
}
