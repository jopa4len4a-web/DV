import { AntiShadowCfg } from '@/lib/antiShadow';

export const API_URL = process.env.NEXT_PUBLIC_API_URL || '';
const API = API_URL;

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, {
    credentials: 'include',
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export type DashboardStats = {
  accounts_total: number;
  accounts_active: number;
  likes_sent_today: number;
  likes_received_today: number;
  mutual_today: number;
  leads_total: number;
  leads_warming: number;
  leads_converted: number;
  shadow_warnings: number;
};

export type TgAccount = {
  id: number;
  label: string;
  phone: string;
  session_path: string;
  template_id?: number;
  status: string;
  daivinchik_registered: boolean;
  profile_complete: boolean;
  likes_sent_today: number;
  likes_received_today: number;
  mutual_today: number;
  shadow_score: number;
  last_error: string;
  last_action_at?: string | null;
  created_at?: string;
};

export type TelegramProfile = {
  user_id: number;
  username: string;
  first_name: string;
  last_name: string;
  phone: string;
  photo_url: string;
  about: string;
  last_online_at?: string | null;
};

export type AccountSwipe = {
  id: number;
  action: string;
  profile_name: string;
  score: number;
  reason: string;
  created_at: string;
};

export type AccountLead = {
  id: number;
  display_name: string;
  tg_username: string;
  stage: string;
  message_count: number;
  updated_at: string;
};

export type AccountDetail = TgAccount & {
  last_ping_at?: string | null;
  telegram?: TelegramProfile | null;
  telegram_error: string;
  template?: ProfileTemplate | null;
  leads_total: number;
  leads_warming: number;
  leads_converted: number;
  swipes_likes: number;
  swipes_skips: number;
  swipes_incoming: number;
  recent_swipes: AccountSwipe[];
  recent_leads: AccountLead[];
  anti_shadow_custom?: boolean;
  anti_shadow?: AntiShadowCfg | null;
};

export type TemplateAccount = {
  id: number;
  label: string;
  phone: string;
  status: string;
  daivinchik_registered: boolean;
};

export type ProfileApply = {
  account_id: number;
  label: string;
  ok: boolean;
  skipped: boolean;
  error: string;
};

export type ProfileTemplate = {
  id: number;
  name: string;
  gender: string;
  age: number;
  city: string;
  bio: string;
  looking_for: string;
  photos: string[];
  is_active: boolean;
  bound_accounts?: TemplateAccount[];
  applied?: ProfileApply[];
};

export type Lead = {
  id: number;
  account_id: number;
  campaign_id?: number | null;
  tg_user_id: number;
  tg_username: string;
  display_name: string;
  stage: string;
  contact_shared: boolean;
  offer_sent: boolean;
  message_count: number;
  created_at: string;
  updated_at: string;
  account_label: string;
  account_phone: string;
  last_message_preview: string;
  last_message_at?: string | null;
  last_message_direction: string;
};

export type LeadMessage = {
  id: number;
  direction: string;
  text: string;
  created_at: string;
};

export type LeadDetail = Lead & {
  messages: LeadMessage[];
  account_session: string;
  messages_in: number;
  messages_out: number;
};

export type FilterRule = {
  id: number;
  name: string;
  min_age: number;
  max_age: number;
  cities: string[];
  skip_keywords: string[];
  require_photo: boolean;
  is_active: boolean;
};

export type WorkerStatus = {
  running: boolean;
  active_accounts: number[];
  last_tick: string | null;
  message: string;
};

export const api = {
  stats: () => req<DashboardStats>('/api/stats'),
  workerStatus: () => req<WorkerStatus>('/api/worker/status'),
  workerStart: () => req('/api/worker/start', { method: 'POST' }),
  workerStop: () => req('/api/worker/stop', { method: 'POST' }),
  accounts: () => req<TgAccount[]>('/api/accounts'),
  createAccount: (body: Partial<TgAccount>) =>
    req<TgAccount>('/api/accounts', { method: 'POST', body: JSON.stringify(body) }),
  updateAccount: (id: number, body: Partial<TgAccount>) =>
    req<TgAccount>(`/api/accounts/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  activateAccount: (id: number) => req(`/api/accounts/${id}/activate`, { method: 'POST' }),
  pauseAccount: (id: number) => req(`/api/accounts/${id}/pause`, { method: 'POST' }),
  deleteAccount: (id: number) => req(`/api/accounts/${id}`, { method: 'DELETE' }),
  registerAccount: (id: number) => req(`/api/accounts/${id}/register`, { method: 'POST' }),
  accountDetail: (id: number) => req<AccountDetail>(`/api/accounts/${id}`),
  accountTelegram: (id: number) => req<TelegramProfile>(`/api/accounts/${id}/telegram`),
  loginStart: (body: { label: string; phone: string }) =>
    req<{ login_id: string; phone: string; phone_masked: string; code_length: number }>(
      '/api/accounts/login/start',
      { method: 'POST', body: JSON.stringify(body) },
    ),
  loginVerify: (body: { login_id: string; code: string }) =>
    req<{ ok: boolean; needs_password: boolean; account: TgAccount | null }>(
      '/api/accounts/login/verify',
      { method: 'POST', body: JSON.stringify(body) },
    ),
  loginPassword: (body: { login_id: string; password: string }) =>
    req<{ ok: boolean; account: TgAccount }>(
      '/api/accounts/login/password',
      { method: 'POST', body: JSON.stringify(body) },
    ),
  loginResend: (login_id: string) =>
    req('/api/accounts/login/resend', { method: 'POST', body: JSON.stringify({ login_id }) }),
  loginCancel: (login_id: string) =>
    req('/api/accounts/login/cancel', { method: 'POST', body: JSON.stringify({ login_id }) }),
  importSession: async (label: string, file: File) => {
    const fd = new FormData();
    fd.append('label', label);
    fd.append('file', file);
    const r = await fetch(`${API}/api/accounts/import-session`, { method: 'POST', body: fd, credentials: 'include' });
    if (!r.ok) throw new Error(await r.text());
    return r.json() as Promise<TgAccount>;
  },
  acceptLikes: (id: number) =>
    req<{ ok: boolean; accepted: number; mutual: number; stopped_reason: string }>(
      `/api/accounts/${id}/accept-likes`,
      { method: 'POST' },
    ),
  applyProfile: (id: number) =>
    req<ProfileApply>(`/api/accounts/${id}/apply-profile`, { method: 'POST' }),
  pingAccount: (id: number) =>
    req<{ ok: boolean; last_ping_at: string }>(`/api/accounts/${id}/ping`, { method: 'POST' }),
  setTelegramName: (id: number, body: { first_name: string; last_name?: string; about?: string }) =>
    req(`/api/accounts/${id}/telegram-name`, { method: 'POST', body: JSON.stringify(body) }),
  setTelegramPhoto: async (id: number, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    const r = await fetch(`${API}/api/accounts/${id}/telegram-photo`, { method: 'POST', body: fd, credentials: 'include' });
    if (!r.ok) throw new Error(await r.text());
    return r.json() as Promise<{ ok: boolean; path: string }>;
  },
  templates: () => req<ProfileTemplate[]>('/api/templates'),
  createTemplate: (body: Partial<ProfileTemplate>) =>
    req<ProfileTemplate>('/api/templates', { method: 'POST', body: JSON.stringify(body) }),
  updateTemplate: (id: number, body: Partial<ProfileTemplate>) =>
    req<ProfileTemplate>(`/api/templates/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteTemplate: (id: number) => req(`/api/templates/${id}`, { method: 'DELETE' }),
  bindTemplate: (id: number, account_id: number) =>
    req<ProfileTemplate>(`/api/templates/${id}/bind`, {
      method: 'POST',
      body: JSON.stringify({ account_id }),
    }),
  unbindTemplate: (id: number, account_id: number) =>
    req<ProfileTemplate>(`/api/templates/${id}/unbind`, {
      method: 'POST',
      body: JSON.stringify({ account_id }),
    }),
  leads: () => req<Lead[]>('/api/leads'),
  leadDetail: (id: number) => req<LeadDetail>(`/api/leads/${id}`),
  sendLeadMessage: (id: number, text: string) =>
    req<LeadMessage>(`/api/leads/${id}/messages`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),
  filters: () => req<FilterRule[]>('/api/filters'),
  createFilter: (body: Partial<FilterRule>) =>
    req<FilterRule>('/api/filters', { method: 'POST', body: JSON.stringify(body) }),
  updateFilter: (id: number, body: Partial<FilterRule>) =>
    req<FilterRule>(`/api/filters/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  logs: () => req<{ id: number; level: string; source: string; message: string; created_at: string }[]>('/api/logs'),
  swipes: () => req<{ id: number; action: string; profile_name: string; score: number; reason: string }[]>('/api/swipes'),
  swipeSeries: () => req<{ hour: string; likes: number; skips: number; incoming: number }[]>('/api/stats/series'),
  antiShadow: () => req<AntiShadowCfg>('/api/settings/anti-shadow'),
  saveAntiShadow: (body: AntiShadowCfg) =>
    req('/api/settings/anti-shadow', { method: 'PUT', body: JSON.stringify(body) }),
  saveAccountAntiShadow: (id: number, body: AntiShadowCfg & { custom: boolean }) =>
    req<AntiShadowCfg & { custom: boolean }>(`/api/accounts/${id}/anti-shadow`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  uploadPhoto: async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    const r = await fetch(`${API}/api/uploads/photo`, { method: 'POST', body: fd, credentials: 'include' });
    if (!r.ok) throw new Error(await r.text());
    return r.json() as Promise<{ path: string }>;
  },
};
