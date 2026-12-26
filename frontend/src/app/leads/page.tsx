'use client';

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  IconChevronLeft,
  IconExternal,
  IconHeart,
  IconSearch,
  IconSend,
  IconX,
} from '@/components/icons';
import { KV, Spinner } from '@/components/ui/Primitives';
import { api, Lead, LeadDetail, LeadMessage } from '@/lib/api';

function fmtTime(iso: string | null | undefined) {
  if (!iso) return '';
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return '';
  const now = new Date();
  return d.toDateString() === now.toDateString()
    ? d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' });
}

function fmtFull(iso: string | null | undefined) {
  if (!iso) return '—';
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('ru-RU', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function contactName(l: Pick<Lead, 'display_name' | 'tg_username' | 'id'>) {
  return l.display_name || (l.tg_username ? `@${l.tg_username}` : `Чат #${l.id}`);
}

function initials(name: string) {
  return (
    name
      .replace(/^@/, '')
      .split(/[\s._-]+/)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase() || '')
      .join('') || '?'
  );
}

function parseApiError(e: unknown) {
  const raw = e instanceof Error ? e.message : 'Ошибка';
  try {
    const j = JSON.parse(raw);
    if (typeof j?.detail === 'string') return j.detail;
    if (Array.isArray(j?.detail)) return j.detail.map((d: { msg?: string }) => d.msg).join(', ');
  } catch {
    /* not json */
  }
  return raw.slice(0, 280);
}

export default function LeadsPage() {
  const [list, setList] = useState<Lead[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<LeadDetail | null>(null);
  const [query, setQuery] = useState('');
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [profileOpen, setProfileOpen] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);

  const loadList = useCallback(async () => {
    try {
      setList(await api.leads());
      setError(null);
    } catch {
      setError('Не удалось загрузить чаты');
    }
  }, []);

  const loadDetail = useCallback(async (id: number, soft = false) => {
    if (!soft) setLoadingDetail(true);
    try {
      setDetail(await api.leadDetail(id));
      setError(null);
    } catch (e) {
      setError(parseApiError(e));
    } finally {
      if (!soft) setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    loadList();
    const id = setInterval(loadList, 4000);
    return () => clearInterval(id);
  }, [loadList]);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const id = Number(new URLSearchParams(window.location.search).get('id'));
    if (id && !Number.isNaN(id)) setSelectedId(id);
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const url = new URL(window.location.href);
    if (selectedId != null) url.searchParams.set('id', String(selectedId));
    else url.searchParams.delete('id');
    window.history.replaceState({}, '', `${url.pathname}${url.search}`);
  }, [selectedId]);

  useEffect(() => {
    if (selectedId == null) {
      setDetail(null);
      setProfileOpen(false);
      return;
    }
    loadDetail(selectedId);
    const id = setInterval(() => loadDetail(selectedId, true), 2500);
    return () => clearInterval(id);
  }, [selectedId, loadDetail]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [detail?.messages?.length, selectedId]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return list;
    return list.filter((l) => {
      const hay = [
        l.display_name,
        l.tg_username,
        l.account_label,
        l.account_phone,
        l.last_message_preview,
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [list, query]);

  const select = (id: number) => {
    setSelectedId(id);
    setProfileOpen(false);
    setDraft('');
  };

  const backToList = () => {
    setSelectedId(null);
    setDetail(null);
    setProfileOpen(false);
  };

  const send = async (e?: FormEvent) => {
    e?.preventDefault();
    const content = draft.trim();
    if (!content || selectedId == null || sending) return;
    setSending(true);
    setError(null);
    const optimistic: LeadMessage = {
      id: -Date.now(),
      direction: 'out',
      text: content,
      created_at: new Date().toISOString(),
    };
    setDraft('');
    setDetail((prev) =>
      prev ? { ...prev, messages: [...prev.messages, optimistic] } : prev,
    );
    try {
      await api.sendLeadMessage(selectedId, content);
      await Promise.all([loadDetail(selectedId, true), loadList()]);
    } catch (err) {
      setDetail((prev) =>
        prev ? { ...prev, messages: prev.messages.filter((m) => m.id !== optimistic.id) } : prev,
      );
      setDraft(content);
      setError(parseApiError(err));
    } finally {
      setSending(false);
      taRef.current?.focus();
    }
  };

  return (
    <div className="cf-messenger" data-chat-open={selectedId != null ? 'true' : 'false'}>
      <aside
        className={[
          'flex w-full shrink-0 flex-col border-r border-border bg-bg-rail md:w-[300px]',
          selectedId ? 'hidden md:flex' : 'flex',
        ].join(' ')}
      >
        <div className="border-b border-border-soft px-3 py-3">
          <div className="mb-2.5 flex items-center justify-between">
            <h1 className="text-[15px] font-semibold tracking-tight">Чаты</h1>
            <span className="cf-badge">{list.length}</span>
          </div>
          <div className="relative">
            <IconSearch
              size={13}
              className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-fg-muted"
            />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Поиск по имени, @username, аккаунту"
              className="cf-input w-full pl-[30px]"
            />
          </div>
        </div>

        <div className="cf-scroll flex-1 overflow-y-auto pb-[calc(4.5rem+env(safe-area-inset-bottom))] md:pb-0">
          {filtered.map((d) => {
            const active = d.id === selectedId;
            const name = contactName(d);
            return (
              <button
                key={d.id}
                type="button"
                onClick={() => select(d.id)}
                className={[
                  'flex w-full gap-3 border-b border-border-soft px-3 py-3 text-left transition-colors md:py-2.5',
                  active ? 'bg-bg-active' : 'hover:bg-bg-hover',
                ].join(' ')}
              >
                <span className="cf-avatar mt-0.5 !h-11 !w-11 !text-[12px] md:!h-10 md:!w-10">
                  {initials(name)}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-[14.5px] font-medium md:text-[13.5px]">{name}</span>
                    <span className="cf-num ml-auto shrink-0 text-[11px] text-fg-muted">
                      {fmtTime(d.last_message_at || d.updated_at)}
                    </span>
                  </span>
                  <span className="mt-0.5 block truncate text-[12.5px] text-fg-tertiary">
                    {d.last_message_direction === 'out' ? 'Вы: ' : ''}
                    {d.last_message_preview || 'Нет сообщений'}
                  </span>
                  <span className="mt-1 block truncate text-[11px] text-fg-muted">
                    {d.account_label || 'аккаунт'}
                    {d.tg_username ? ` · @${d.tg_username}` : ''}
                  </span>
                </span>
              </button>
            );
          })}
          {filtered.length === 0 && (
            <div className="px-4 py-16 text-center">
              <div className="mx-auto mb-2 grid h-9 w-9 place-items-center rounded-lg border border-border bg-bg-subtle text-fg-tertiary">
                <IconHeart size={16} />
              </div>
              <p className="text-[13px] font-medium">{error || (query ? 'Ничего не найдено' : 'Нет чатов')}</p>
              <p className="mt-1 text-[12px] text-fg-tertiary">
                Матчи из Дайвинчика появятся здесь — все аккаунты в одном месте
              </p>
            </div>
          )}
        </div>
      </aside>

      <section
        className={['min-w-0 flex-1 flex-col', selectedId ? 'flex' : 'hidden md:flex'].join(' ')}
      >
        {!selectedId || !detail ? (
          <div className="hidden flex-1 flex-col items-center justify-center gap-2 text-fg-tertiary md:flex">
            {loadingDetail ? (
              <Spinner size={16} />
            ) : (
              <>
                <p className="text-[14px] font-medium text-fg-secondary">Выберите чат</p>
                <p className="text-[13px]">Слева — матчи, справа откроется переписка</p>
                {error && <p className="mt-2 text-[12px] text-danger">{error}</p>}
              </>
            )}
          </div>
        ) : (
          <>
            <header className="flex h-14 shrink-0 items-center gap-2 border-b border-border-soft px-2 md:gap-3 md:px-4">
              <button
                type="button"
                onClick={backToList}
                className="cf-icon-btn md:hidden"
                aria-label="Назад к чатам"
              >
                <IconChevronLeft size={22} />
              </button>
              <button
                type="button"
                onClick={() => setProfileOpen(true)}
                className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md px-1 py-1 text-left transition-colors hover:bg-bg-hover"
              >
                <span className="cf-avatar !h-9 !w-9 !text-[12px]">
                  {initials(contactName(detail))}
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-[15px] font-semibold md:text-[14px]">
                    {contactName(detail)}
                  </span>
                  <span className="block truncate text-[11.5px] text-fg-muted">
                    {detail.tg_username ? `@${detail.tg_username}` : detail.tg_user_id || 'без username'}
                    {' · '}
                    {detail.account_label || 'аккаунт'}
                  </span>
                </span>
              </button>
            </header>

            <div ref={scrollRef} className="cf-scroll cf-messenger-thread relative flex-1 overflow-y-auto px-3 py-3 md:px-4 md:py-4">
              {loadingDetail && detail.messages.length === 0 ? (
                <div className="flex h-full items-center justify-center text-fg-tertiary">
                  <Spinner size={16} />
                </div>
              ) : detail.messages.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center gap-1 text-center text-fg-tertiary">
                  <p className="text-[13px] font-medium text-fg-secondary">Пока нет сообщений</p>
                  <p className="text-[12px]">Напишите первым — сообщение уйдёт в Telegram</p>
                </div>
              ) : (
                <div className="mx-auto flex max-w-[720px] flex-col gap-1.5 md:gap-2">
                  {[...detail.messages]
                    .sort(
                      (a, b) =>
                        new Date(a.created_at).getTime() - new Date(b.created_at).getTime(),
                    )
                    .map((m) => (
                      <Bubble key={m.id} msg={m} />
                    ))}
                </div>
              )}
            </div>

            <form
              onSubmit={send}
              className="cf-messenger-composer shrink-0 border-t border-border-soft bg-bg px-3 py-2 md:px-4 md:py-3"
            >
              {error && selectedId && (
                <p className="mx-auto mb-2 max-w-[720px] text-[12px] text-danger">{error}</p>
              )}
              <div className="mx-auto flex max-w-[720px] items-end gap-2">
                <textarea
                  ref={taRef}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      void send();
                    }
                  }}
                  rows={1}
                  placeholder="Сообщение…"
                  className="cf-textarea max-h-32 min-h-[44px] flex-1 resize-none !rounded-2xl text-[15px] md:min-h-[42px] md:!rounded-md md:text-[13.5px]"
                />
                <button
                  type="submit"
                  disabled={!draft.trim() || sending}
                  className="cf-btn-accent h-11 w-11 shrink-0 !rounded-full !px-0 md:h-[42px] md:w-[42px] md:!rounded-md"
                  title="Отправить в Telegram"
                >
                  {sending ? <Spinner size={14} /> : <IconSend size={16} />}
                </button>
              </div>
              <p className="mx-auto mt-1.5 hidden max-w-[720px] text-[11px] text-fg-muted md:block">
                Enter — отправить · Shift+Enter — новая строка · уходит с аккаунта «
                {detail.account_label}»
              </p>
            </form>
          </>
        )}
      </section>

      {profileOpen && detail && (
        <ProfileSidebar detail={detail} onClose={() => setProfileOpen(false)} />
      )}
    </div>
  );
}

function Bubble({ msg }: { msg: LeadMessage }) {
  const outgoing = msg.direction === 'out';
  return (
    <div className={`flex ${outgoing ? 'justify-end' : 'justify-start'}`}>
      <div className={`cf-bubble ${outgoing ? 'cf-bubble-out' : 'cf-bubble-in'}`}>
        <div className="mb-0.5 flex items-center gap-1.5 text-[10.5px] font-medium uppercase tracking-wide text-fg-muted">
          {outgoing ? 'Вы' : 'Лид'}
          <span className="ml-auto font-normal normal-case tracking-normal">{fmtTime(msg.created_at)}</span>
        </div>
        <div className="whitespace-pre-wrap break-words">{msg.text}</div>
      </div>
    </div>
  );
}

function ProfileSidebar({ detail, onClose }: { detail: LeadDetail; onClose: () => void }) {
  const name = contactName(detail);
  const tgHref = detail.tg_username
    ? `https://t.me/${detail.tg_username}`
    : detail.tg_user_id
      ? `tg://user?id=${detail.tg_user_id}`
      : '';

  return (
    <aside className="fixed inset-0 z-[60] flex w-full flex-col border-l border-border bg-bg-rail md:static md:inset-auto md:z-auto md:w-[320px] md:shrink-0">
      <div className="flex h-14 items-center justify-between border-b border-border-soft px-4">
        <h2 className="text-[14px] font-semibold">Контакт</h2>
        <button type="button" className="cf-icon-btn" onClick={onClose} title="Закрыть">
          <IconX size={16} />
        </button>
      </div>

      <div className="cf-scroll flex-1 space-y-5 overflow-y-auto px-4 py-4">
        <section>
          <div className="mb-3 flex items-center gap-3">
            <span className="cf-avatar !h-12 !w-12 !text-[14px]">{initials(name)}</span>
            <div className="min-w-0">
              <div className="truncate text-[15px] font-semibold">{name}</div>
              {tgHref ? (
                <a
                  href={tgHref}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[12.5px] text-accent no-underline hover:underline"
                >
                  {detail.tg_username ? `@${detail.tg_username}` : 'Открыть в Telegram'}
                  <IconExternal size={11} />
                </a>
              ) : (
                <span className="text-[12.5px] text-fg-muted">username нет</span>
              )}
            </div>
          </div>
          <div className="divide-y divide-border-soft">
            <KV label="Username" value={detail.tg_username ? `@${detail.tg_username}` : '—'} />
            <KV label="Telegram ID" value={detail.tg_user_id || '—'} mono />
            <KV label="Имя" value={detail.display_name || '—'} />
          </div>
        </section>

        <section className="border-t border-border-soft pt-4">
          <h3 className="mb-3 text-[12px] font-semibold uppercase tracking-wide text-fg-muted">
            На каком аккаунте
          </h3>
          <div className="divide-y divide-border-soft">
            <KV label="Аккаунт" value={detail.account_label || '—'} />
            <KV label="Телефон" value={detail.account_phone ? `+${detail.account_phone.replace(/^\+/, '')}` : '—'} />
          </div>
        </section>

        <section className="border-t border-border-soft pt-4">
          <h3 className="mb-3 text-[12px] font-semibold uppercase tracking-wide text-fg-muted">
            Диалог
          </h3>
          <div className="divide-y divide-border-soft">
            <KV label="Сообщений" value={detail.messages.length} mono />
            <KV label="Входящие" value={detail.messages_in} mono />
            <KV label="Исходящие" value={detail.messages_out} mono />
            <KV label="Первый контакт" value={fmtFull(detail.created_at)} />
            <KV label="Последнее" value={fmtFull(detail.last_message_at || detail.updated_at)} />
            <KV label="Контакт" value={detail.contact_shared ? 'есть' : 'нет'} />
          </div>
        </section>
      </div>
    </aside>
  );
}
