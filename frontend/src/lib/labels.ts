/** Подписи статусов и действий — только русский, без idle / like / info. */

export const ACCOUNT_STATUS: Record<string, string> = {
  idle: 'Ожидание',
  connecting: 'Подключение',
  active: 'Активен',
  paused: 'Пауза',
  shadow: 'Теневой бан',
  banned: 'Бан',
};

export const LEAD_STAGE: Record<string, string> = {
  matched: 'Матч',
  warming: 'Прогрев',
  offered: 'Оффер',
  converted: 'Конверсия',
  ignored: 'Игнор',
};

export const LOG_LEVEL: Record<string, string> = {
  info: 'Инфо',
  warning: 'Внимание',
  warn: 'Внимание',
  error: 'Ошибка',
  critical: 'Ошибка',
};

export const SWIPE_ACTION: Record<string, string> = {
  like: 'Лайк',
  skip: 'Пропуск',
  accept_incoming: 'Входящий',
};

export function accountStatus(status: string) {
  return ACCOUNT_STATUS[status] ?? status;
}

export function leadStage(stage: string) {
  return LEAD_STAGE[stage] ?? stage;
}

export function logLevel(level: string) {
  return LOG_LEVEL[level] ?? level;
}

export function swipeAction(action: string) {
  return SWIPE_ACTION[action] ?? action;
}
